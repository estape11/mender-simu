"""mender-connect emulation for one device (Troubleshoot add-on).

Keeps the deviceconnect websocket open (reconnecting with exponential
backoff like the real daemon) and answers the sub-protocols the backend
relays from the UI / mender-cli:

* control: ``ping`` → ``pong``, ``open`` → ``accept`` (version 1; shell,
  mender client and, if enabled, file transfer v2), ``close``.
* shell: ``new`` spawns a :class:`FakeShell` for the session (``sid``),
  ``shell`` feeds it keystrokes and returns the output, ``resize``,
  ``stop``; the device pings each shell session every 60 s and stops it
  when the pong is missing (mender-connect's healthcheck).
* file transfer (v1/v2): ``stat`` → ``file_info``, ``get_file`` →
  ``file_chunk`` stream ending in an empty chunk, ``put_file`` +
  ``file_chunk`` → one ``ack`` at the end; all on the virtual filesystem.
* mender client: ``check-update`` / ``send-inventory`` trigger a poll.
* port forward: answered with an error (not supported).

``handle()`` is pure enough to test with a fake websocket: it decides the
replies and sends them through ``send()``.
"""

import asyncio
import logging
import random
import time
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Callable, Dict, List, Optional

import aiohttp

from ..client.deviceconnect import (
    CTRL_ACCEPT,
    CTRL_CLOSE,
    CTRL_ERROR,
    CTRL_OPEN,
    CTRL_PING,
    CTRL_PONG,
    FT_ACK,
    FT_CHUNK,
    FT_ERROR,
    FT_FILE_INFO,
    FT_GET,
    FT_PUT,
    FT_STAT,
    MC_CHECK_UPDATE,
    MC_SEND_INVENTORY,
    PROP_OFFSET,
    PROP_STATUS,
    PROP_TERMINAL_HEIGHT,
    PROP_TERMINAL_WIDTH,
    PROP_TIMEOUT,
    PROP_USER_ID,
    PROTO_CONTROL,
    PROTO_FILE_TRANSFER,
    PROTO_FILE_TRANSFER_V2,
    PROTO_MENDER_CLIENT,
    PROTO_PORT_FORWARD,
    PROTO_PORT_FORWARD_V2,
    PROTO_SHELL,
    PROTOCOL_VERSION,
    SHELL_DATA,
    SHELL_NEW,
    SHELL_PING,
    SHELL_PONG,
    SHELL_RESIZE,
    SHELL_STOP,
    STATUS_CONTROL,
    STATUS_ERROR,
    STATUS_NORMAL,
    DeviceConnectClient,
    ProtoMsg,
    encode,
    decode,
    pack_body,
    unpack_body,
)
from .shell import FakeShell
from .vfs import VirtualFS

logger = logging.getLogger(__name__)

#: Bytes per ``file_chunk`` (the backend caps frames at a few MiB).
CHUNK_SIZE = 16 * 1024
#: Largest upload kept in the virtual filesystem (uploads live in memory).
MAX_UPLOAD_BYTES = 32 * 1024 * 1024
#: Shell healthcheck, as in mender-connect (ping every 60 s, pong within 5 s).
HEALTHCHECK_INTERVAL = 60
HEALTHCHECK_TIMEOUT = 5
#: Reconnect backoff bounds (mender-connect caps at 30 min; demos prefer less).
DEFAULT_RECONNECT_MAX_S = 300
DEFAULT_MAX_SHELLS = 1
DEFAULT_MAX_DEVICES = 25


@dataclass
class ShellSession:
    shell: FakeShell
    user_id: str = ""
    last_pong: float = field(default_factory=time.monotonic)
    pinger: Optional[asyncio.Task] = None


@dataclass
class Upload:
    proto: int
    path: str
    mode: int
    buffer: bytearray = field(default_factory=bytearray)


class ConnectSession:
    """Websocket loop + protocol handlers of one simulated device."""

    def __init__(
        self,
        device_id: str,
        hostname: str,
        client: Optional[DeviceConnectClient],
        token_getter: Callable[[], Optional[str]],
        fs_builder: Callable[[], VirtualFS],
        inventory_getter: Callable[[], Dict[str, Any]],
        components_getter: Optional[Callable[[], Dict[str, Dict[str, Any]]]] = None,
        on_check_update: Optional[Callable[[], None]] = None,
        on_send_inventory: Optional[Callable[[], None]] = None,
        file_transfer: bool = True,
        max_shells: int = DEFAULT_MAX_SHELLS,
        reconnect_max_s: float = DEFAULT_RECONNECT_MAX_S,
    ):
        self.device_id = device_id
        self.hostname = hostname
        self.client = client
        self.token_getter = token_getter
        self.fs_builder = fs_builder
        self.inventory_getter = inventory_getter
        self.components_getter = components_getter
        self.on_check_update = on_check_update
        self.on_send_inventory = on_send_inventory
        self.file_transfer = file_transfer
        self.max_shells = max(1, int(max_shells))
        self.reconnect_max_s = max(1.0, float(reconnect_max_s))

        self.ws: Optional[Any] = None
        self.connected = False
        self.shells: Dict[str, ShellSession] = {}
        self.uploads: Dict[str, Upload] = {}
        self._fs: Optional[VirtualFS] = None
        self._running = False
        self._send_lock = asyncio.Lock()
        self.connections = 0

    # ------------------------------------------------------------ lifecycle
    @property
    def fs(self) -> VirtualFS:
        if self._fs is None:
            self._fs = self.fs_builder()
        return self._fs

    async def run(self) -> None:
        """Connect, serve, reconnect with backoff until ``stop()``."""
        self._running = True
        backoff = 1.0
        while self._running:
            token = self.token_getter()
            if not token or self.client is None:
                await asyncio.sleep(5)
                continue
            try:
                ws = await self.client.connect(token)
            except (aiohttp.ClientError, asyncio.TimeoutError, OSError) as e:
                logger.warning(
                    f"Device {self.device_id} - mender-connect: connection failed "
                    f"({e}); retrying in {backoff:.0f}s"
                )
                await asyncio.sleep(backoff + random.uniform(0, backoff / 2))
                backoff = min(backoff * 2, self.reconnect_max_s)
                continue
            if not self._running:
                await ws.close()
                break
            self.ws = ws
            self.connected = True
            self.connections += 1
            connected_at = time.monotonic()
            logger.info(f"Device {self.device_id} - mender-connect: connected")
            try:
                await self._serve(ws)
            except asyncio.CancelledError:
                await self._disconnect()
                raise
            except Exception as e:  # pragma: no cover - defensive
                logger.error(
                    f"Device {self.device_id} - mender-connect loop error: {e}"
                )
            await self._disconnect()
            if not self._running:
                break
            uptime = time.monotonic() - connected_at
            backoff = 1.0 if uptime > 60 else min(backoff * 2, self.reconnect_max_s)
            logger.info(
                f"Device {self.device_id} - mender-connect: disconnected after "
                f"{uptime:.0f}s; reconnecting in {backoff:.0f}s"
            )
            await asyncio.sleep(backoff + random.uniform(0, backoff / 2))

    async def stop(self) -> None:
        self._running = False
        await self._disconnect()

    async def _disconnect(self) -> None:
        self.connected = False
        await self.close_sessions()
        ws, self.ws = self.ws, None
        if ws is not None and not ws.closed:
            try:
                await ws.close()
            except Exception:  # pragma: no cover - best effort
                pass

    async def close_sessions(self) -> None:
        for sid in list(self.shells):
            self._drop_shell(sid)
        self.uploads.clear()

    async def _serve(self, ws: aiohttp.ClientWebSocketResponse) -> None:
        async for frame in ws:
            if frame.type == aiohttp.WSMsgType.BINARY:
                try:
                    msg = decode(frame.data)
                except ValueError as e:
                    logger.warning(f"Device {self.device_id} - mender-connect: {e}")
                    continue
                try:
                    await self.handle(msg)
                except Exception as e:
                    # One bad frame must not drop the websocket (and with it
                    # every shell session of the device).
                    logger.warning(
                        f"Device {self.device_id} - mender-connect: error handling "
                        f"{msg.typ!r} on proto {msg.proto}: {e}"
                    )
                    await self.send(
                        self._control_error(msg, f"internal error: {e}", close=False)
                    )
            elif frame.type in (
                aiohttp.WSMsgType.CLOSE,
                aiohttp.WSMsgType.CLOSING,
                aiohttp.WSMsgType.CLOSED,
                aiohttp.WSMsgType.ERROR,
            ):
                break

    async def send(self, msg: ProtoMsg) -> None:
        ws = self.ws
        if ws is None or getattr(ws, "closed", False):
            return
        try:
            async with self._send_lock:
                await ws.send_bytes(encode(msg))
        except (aiohttp.ClientError, ConnectionError, RuntimeError) as e:
            # The peer went away between the check and the write; the serve
            # loop sees the close and reconnects.
            logger.debug(f"Device {self.device_id} - mender-connect: send failed: {e}")

    # ------------------------------------------------------------ dispatch
    async def handle(self, msg: ProtoMsg) -> List[ProtoMsg]:
        """Handle one incoming frame; returns (and sends) the replies."""
        if msg.proto == PROTO_CONTROL:
            replies = self._handle_control(msg)
        elif msg.proto == PROTO_SHELL:
            replies = self._handle_shell(msg)
        elif msg.proto in (PROTO_FILE_TRANSFER, PROTO_FILE_TRANSFER_V2):
            replies = self._handle_file_transfer(msg)
        elif msg.proto == PROTO_MENDER_CLIENT:
            replies = self._handle_mender_client(msg)
        elif msg.proto in (PROTO_PORT_FORWARD, PROTO_PORT_FORWARD_V2):
            replies = [
                self._ft_error(
                    msg, "port forwarding is not supported by the simulated device"
                )
            ]
        else:
            replies = [
                self._control_error(msg, f"unknown protocol {msg.proto}", close=False)
            ]
        for reply in replies:
            await self.send(reply)
        return replies

    # -- control
    def _control_error(self, msg: ProtoMsg, text: str, close: bool) -> ProtoMsg:
        body: Dict[str, Any] = {
            "err": text,
            "close": close,
            "msgproto": msg.proto,
            "msgtype": msg.typ,
        }
        return ProtoMsg(PROTO_CONTROL, CTRL_ERROR, msg.sid, {}, pack_body(body))

    def _handle_control(self, msg: ProtoMsg) -> List[ProtoMsg]:
        if msg.typ == CTRL_PING:
            return [ProtoMsg(PROTO_CONTROL, CTRL_PONG, msg.sid)]
        if msg.typ == CTRL_OPEN:
            try:
                versions = unpack_body(msg.body).get("versions") or []
            except Exception:
                return [self._control_error(msg, "malformed handshake request", True)]
            if not isinstance(versions, (list, tuple)):
                return [self._control_error(msg, "malformed handshake request", True)]
            if PROTOCOL_VERSION not in versions:
                return [
                    self._control_error(
                        msg,
                        f"handshake rejected: require version {PROTOCOL_VERSION}",
                        True,
                    )
                ]
            protocols = [PROTO_SHELL, PROTO_MENDER_CLIENT]
            if self.file_transfer:
                protocols.append(PROTO_FILE_TRANSFER_V2)
            body = {"version": PROTOCOL_VERSION, "protocols": protocols}
            return [ProtoMsg(PROTO_CONTROL, CTRL_ACCEPT, msg.sid, {}, pack_body(body))]
        if msg.typ == CTRL_CLOSE:
            self.uploads.pop(msg.sid, None)
            return []
        if msg.typ == CTRL_ERROR:
            try:
                err = unpack_body(msg.body)
            except Exception:
                err = {}
            logger.warning(
                f"Device {self.device_id} - mender-connect: error from peer: "
                f"{err.get('err', '?')}"
            )
            if err.get("close"):
                self.uploads.pop(msg.sid, None)
            return []
        if msg.typ in (CTRL_PONG, CTRL_ACCEPT):
            return []
        return [
            self._control_error(
                msg, f"control message not understood: {msg.typ}", False
            )
        ]

    # -- shell
    def _shell_reply(
        self, msg: ProtoMsg, typ: str, status: int, body: bytes = b""
    ) -> ProtoMsg:
        return ProtoMsg(PROTO_SHELL, typ, msg.sid, {PROP_STATUS: status}, body)

    def _drop_shell(self, sid: str) -> None:
        session = self.shells.pop(sid, None)
        if session and session.pinger:
            session.pinger.cancel()

    def _new_shell(self, msg: ProtoMsg) -> FakeShell:
        inventory = self.inventory_getter()
        components = self.components_getter() if self.components_getter else None
        shell = FakeShell(
            hostname=self.hostname,
            inventory=inventory,
            fs=self.fs,
            components=components,
            on_check_update=self.on_check_update,
            on_send_inventory=self.on_send_inventory,
        )
        width = msg.props.get(PROP_TERMINAL_WIDTH)
        height = msg.props.get(PROP_TERMINAL_HEIGHT)
        if isinstance(width, int) and isinstance(height, int):
            shell.resize(width, height)
        return shell

    def _handle_shell(self, msg: ProtoMsg) -> List[ProtoMsg]:
        if msg.typ == SHELL_NEW:
            if not msg.sid:
                msg.sid = str(uuid.uuid4())
            if msg.sid in self.shells:
                return [
                    self._shell_reply(msg, SHELL_NEW, STATUS_NORMAL, b"Shell started")
                ]
            if len(self.shells) >= self.max_shells:
                return [
                    self._shell_reply(
                        msg,
                        SHELL_NEW,
                        STATUS_ERROR,
                        b"failed to start shell: too many shells already running",
                    )
                ]
            shell = self._new_shell(msg)
            session = ShellSession(
                shell=shell, user_id=str(msg.props.get(PROP_USER_ID, ""))
            )
            self.shells[msg.sid] = session
            session.pinger = self._start_pinger(msg.sid)
            logger.info(
                f"Device {self.device_id} - mender-connect: shell session "
                f"{msg.sid[:8]} started (user {session.user_id or '?'})"
            )
            return [
                self._shell_reply(msg, SHELL_NEW, STATUS_NORMAL, b"Shell started"),
                self._shell_reply(msg, SHELL_DATA, STATUS_NORMAL, shell.banner()),
            ]
        session = self.shells.get(msg.sid)
        if msg.typ == SHELL_STOP:
            if session is None:
                return [
                    self._shell_reply(
                        msg,
                        SHELL_STOP,
                        STATUS_ERROR,
                        b"session not found",
                    )
                ]
            self._drop_shell(msg.sid)
            logger.info(
                f"Device {self.device_id} - mender-connect: shell session "
                f"{msg.sid[:8]} stopped"
            )
            return [self._shell_reply(msg, SHELL_STOP, STATUS_NORMAL)]
        if session is None:
            if msg.typ == SHELL_DATA:
                return [
                    self._shell_reply(
                        msg, SHELL_DATA, STATUS_ERROR, b"session not found"
                    )
                ]
            return []
        if msg.typ == SHELL_DATA:
            out = session.shell.feed(msg.body)
            replies = []
            if out:
                replies.append(self._shell_reply(msg, SHELL_DATA, STATUS_NORMAL, out))
            if session.shell.exited:
                self._drop_shell(msg.sid)
                replies.append(self._shell_reply(msg, SHELL_STOP, STATUS_NORMAL))
            return replies
        if msg.typ == SHELL_RESIZE:
            width = msg.props.get(PROP_TERMINAL_WIDTH)
            height = msg.props.get(PROP_TERMINAL_HEIGHT)
            if isinstance(width, int) and isinstance(height, int):
                session.shell.resize(width, height)
            return []
        if msg.typ == SHELL_PONG:
            session.last_pong = time.monotonic()
            return []
        if msg.typ == SHELL_PING:
            return [self._shell_reply(msg, SHELL_PONG, STATUS_CONTROL)]
        return []

    def _start_pinger(self, sid: str) -> Optional[asyncio.Task]:
        try:
            loop = asyncio.get_running_loop()
        except RuntimeError:  # pragma: no cover - no loop (sync tests)
            return None
        return loop.create_task(self._shell_healthcheck(sid))

    async def _shell_healthcheck(self, sid: str) -> None:
        """Ping the peer every 60 s; stop the shell when the pong is missing."""
        try:
            await self._shell_healthcheck_loop(sid)
        except asyncio.CancelledError:
            raise
        except Exception as e:  # pragma: no cover - defensive
            logger.debug(f"Device {self.device_id} - shell healthcheck {sid[:8]}: {e}")

    async def _shell_healthcheck_loop(self, sid: str) -> None:
        while sid in self.shells:
            await asyncio.sleep(HEALTHCHECK_INTERVAL)
            session = self.shells.get(sid)
            if session is None:
                return
            if time.monotonic() - session.last_pong > (
                2 * HEALTHCHECK_INTERVAL + HEALTHCHECK_TIMEOUT
            ):
                logger.info(
                    f"Device {self.device_id} - mender-connect: shell session "
                    f"{sid[:8]} healthcheck failed, stopping"
                )
                self.shells.pop(sid, None)
                await self.send(
                    ProtoMsg(PROTO_SHELL, SHELL_STOP, sid, {PROP_STATUS: STATUS_NORMAL})
                )
                return
            await self.send(
                ProtoMsg(
                    PROTO_SHELL,
                    SHELL_PING,
                    sid,
                    {
                        PROP_STATUS: STATUS_CONTROL,
                        PROP_TIMEOUT: HEALTHCHECK_INTERVAL + HEALTHCHECK_TIMEOUT,
                    },
                )
            )

    # -- file transfer
    def _ft_error(self, msg: ProtoMsg, text: str) -> ProtoMsg:
        body: Dict[str, Any] = {"err": text, "msgtype": msg.typ}
        msgid = msg.props.get("msgid")
        if msgid:
            body["msgid"] = msgid
        return ProtoMsg(msg.proto, FT_ERROR, msg.sid, {}, pack_body(body))

    def _file_info(self, msg: ProtoMsg, path: str) -> ProtoMsg:
        node = self.fs.get(path)
        assert node is not None
        body = {
            "path": path,
            "size": node.size,
            "uid": 0,
            "gid": 0,
            "mode": node.st_mode,
            "modtime": datetime.fromtimestamp(node.mtime, timezone.utc),
        }
        return ProtoMsg(msg.proto, FT_FILE_INFO, msg.sid, {}, pack_body(body))

    def _handle_file_transfer(self, msg: ProtoMsg) -> List[ProtoMsg]:
        if not self.file_transfer:
            return [self._ft_error(msg, "file transfer is disabled on this device")]
        if msg.typ in (FT_STAT, FT_GET, FT_PUT):
            try:
                params = unpack_body(msg.body) or {}
            except Exception:
                return [self._ft_error(msg, "malformed request parameters")]
            if not isinstance(params, dict):
                return [self._ft_error(msg, "malformed request parameters")]
            raw_path = params.get("path")
            if not raw_path or not isinstance(raw_path, str):
                return [
                    self._ft_error(msg, "invalid request parameters: path is required")
                ]
            path = self.fs.normalize(raw_path)
        if msg.typ == FT_STAT:
            if not self.fs.exists(path):
                return [
                    self._ft_error(
                        msg,
                        f"failed to get file info from path '{path}': "
                        "no such file or directory",
                    )
                ]
            return [self._file_info(msg, path)]
        if msg.typ == FT_GET:
            if not self.fs.exists(path):
                return [
                    self._ft_error(
                        msg,
                        f"failed to open file for reading: open {path}: "
                        "no such file or directory",
                    )
                ]
            if self.fs.is_dir(path):
                return [
                    self._ft_error(
                        msg, f"failed to open file for reading: {path} is a directory"
                    )
                ]
            data = self.fs.read(path)
            replies = []
            for offset in range(0, len(data), CHUNK_SIZE):
                chunk = data[offset : offset + CHUNK_SIZE]
                replies.append(
                    ProtoMsg(msg.proto, FT_CHUNK, msg.sid, {PROP_OFFSET: offset}, chunk)
                )
            replies.append(
                ProtoMsg(msg.proto, FT_CHUNK, msg.sid, {PROP_OFFSET: len(data)})
            )
            logger.info(
                f"Device {self.device_id} - mender-connect: file download {path} "
                f"({len(data)} bytes)"
            )
            return replies
        if msg.typ == FT_PUT:
            if self.fs.is_dir(path):
                return [self._ft_error(msg, f"{path} is a directory")]
            if path.startswith("/proc"):
                return [self._ft_error(msg, f"open {path}: permission denied")]
            parent = path.rsplit("/", 1)[0] or "/"
            if self.fs.exists(parent) and not self.fs.is_dir(parent):
                return [self._ft_error(msg, f"open {path}: not a directory")]
            size = params.get("size")
            if isinstance(size, int) and size > MAX_UPLOAD_BYTES:
                return [
                    self._ft_error(
                        msg, f"file too large: {size} bytes (max {MAX_UPLOAD_BYTES})"
                    )
                ]
            mode = params.get("mode")
            self.uploads[msg.sid] = Upload(
                proto=msg.proto,
                path=path,
                mode=int(mode) & 0o777 if isinstance(mode, int) else 0o644,
            )
            if msg.proto == PROTO_FILE_TRANSFER:
                # v1 acknowledges the request before the chunks arrive
                return [ProtoMsg(msg.proto, FT_ACK, msg.sid, {PROP_OFFSET: 0})]
            return []
        if msg.typ == FT_CHUNK:
            upload = self.uploads.get(msg.sid)
            if upload is None:
                return [self._ft_error(msg, "no file transfer in progress")]
            offset = msg.props.get(PROP_OFFSET)
            if isinstance(offset, int) and offset != len(upload.buffer):
                self.uploads.pop(msg.sid, None)
                return [self._ft_error(msg, "unexpected file offset")]
            if msg.body:
                if len(upload.buffer) + len(msg.body) > MAX_UPLOAD_BYTES:
                    self.uploads.pop(msg.sid, None)
                    return [
                        self._ft_error(
                            msg, f"file too large (max {MAX_UPLOAD_BYTES} bytes)"
                        )
                    ]
                upload.buffer.extend(msg.body)
                return []
            self.uploads.pop(msg.sid, None)
            try:
                self.fs.write(upload.path, bytes(upload.buffer), upload.mode)
            except OSError as e:
                return [self._ft_error(msg, f"open {upload.path}: {e}")]
            logger.info(
                f"Device {self.device_id} - mender-connect: file upload {upload.path} "
                f"({len(upload.buffer)} bytes)"
            )
            return [
                ProtoMsg(msg.proto, FT_ACK, msg.sid, {PROP_OFFSET: len(upload.buffer)})
            ]
        if msg.typ == FT_ERROR:
            self.uploads.pop(msg.sid, None)
            return []
        if msg.typ == FT_ACK:
            return []
        return [self._ft_error(msg, f"unknown file transfer message '{msg.typ}'")]

    # -- mender client
    def _handle_mender_client(self, msg: ProtoMsg) -> List[ProtoMsg]:
        if msg.typ == MC_CHECK_UPDATE:
            if self.on_check_update:
                self.on_check_update()
            logger.info(
                f"Device {self.device_id} - mender-connect: check-update requested"
            )
            return [
                ProtoMsg(
                    PROTO_MENDER_CLIENT, msg.typ, msg.sid, {PROP_STATUS: STATUS_NORMAL}
                )
            ]
        if msg.typ == MC_SEND_INVENTORY:
            if self.on_send_inventory:
                self.on_send_inventory()
            logger.info(
                f"Device {self.device_id} - mender-connect: send-inventory requested"
            )
            return [
                ProtoMsg(
                    PROTO_MENDER_CLIENT, msg.typ, msg.sid, {PROP_STATUS: STATUS_NORMAL}
                )
            ]
        return [
            ProtoMsg(
                PROTO_MENDER_CLIENT,
                msg.typ,
                msg.sid,
                {PROP_STATUS: STATUS_ERROR},
                b"unknown message type",
            )
        ]
