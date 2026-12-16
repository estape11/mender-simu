"""Mender Troubleshoot add-on: deviceconnect websocket client and codec.

A device running `mender-connect` keeps a websocket open against
``/api/devices/v1/deviceconnect/connect`` (JWT in ``Authorization``,
subprotocol ``protomsg/msgpack``). Every frame is a msgpack ``ProtoMsg``::

    {"hdr": {"proto": <int>, "typ": "<str>", "sid": "<str>", "props": {}},
     "body": <bytes>}

``proto`` selects the sub-protocol (shell, file transfer, port forward,
mender client, control); ``sid`` is the session the backend assigned. The
backend pings the websocket every 30 s and expects a pong within 60 s
(aiohttp answers automatically); it also drops device frames whose ``sid``
it does not know.
"""

import logging
import struct
from dataclasses import dataclass, field
from typing import Any, Dict, Optional

import aiohttp
import msgpack

from .base import BaseClient

logger = logging.getLogger(__name__)

CONNECT_PATH = "/api/devices/v1/deviceconnect/connect"
SUBPROTOCOL = "protomsg/msgpack"
PROTOCOL_VERSION = 1

# ProtoType (go-lib-micro/ws)
PROTO_SHELL = 1
PROTO_FILE_TRANSFER = 2
PROTO_PORT_FORWARD = 3
PROTO_MENDER_CLIENT = 4
PROTO_FILE_TRANSFER_V2 = PROTO_FILE_TRANSFER + 0x100
PROTO_PORT_FORWARD_V2 = PROTO_PORT_FORWARD + 0x100
PROTO_CONTROL = 0xFFFF

# Control message types
CTRL_PING = "ping"
CTRL_PONG = "pong"
CTRL_OPEN = "open"
CTRL_ACCEPT = "accept"
CTRL_CLOSE = "close"
CTRL_ERROR = "error"

# Shell message types and status values (go-lib-micro/ws/shell)
SHELL_NEW = "new"
SHELL_STOP = "stop"
SHELL_DATA = "shell"
SHELL_RESIZE = "resize"
SHELL_PING = "ping"
SHELL_PONG = "pong"
STATUS_NORMAL = 1
STATUS_ERROR = 2
STATUS_CONTROL = 3

# File transfer message types (go-lib-micro/ws/filetransfer)
FT_GET = "get_file"
FT_PUT = "put_file"
FT_ACK = "ack"
FT_STAT = "stat"
FT_FILE_INFO = "file_info"
FT_CHUNK = "file_chunk"
FT_ERROR = "error"

# Mender client message types
MC_CHECK_UPDATE = "check-update"
MC_SEND_INVENTORY = "send-inventory"

# Port forward message types
PF_NEW = "new"
PF_ERROR = "error"

# Header properties
PROP_STATUS = "status"
PROP_USER_ID = "user_id"
PROP_TERMINAL_WIDTH = "terminal_width"
PROP_TERMINAL_HEIGHT = "terminal_height"
PROP_TIMEOUT = "timeout"
PROP_OFFSET = "offset"


@dataclass
class ProtoMsg:
    """One websocket frame of the mender-connect protocol."""

    proto: int
    typ: str = ""
    sid: str = ""
    props: Dict[str, Any] = field(default_factory=dict)
    body: bytes = b""

    def reply(
        self,
        typ: Optional[str] = None,
        props: Optional[Dict[str, Any]] = None,
        body: bytes = b"",
    ) -> "ProtoMsg":
        """A message on the same protocol and session (typ defaults to ours)."""
        return ProtoMsg(
            self.proto,
            typ if typ is not None else self.typ,
            self.sid,
            props or {},
            body,
        )


def _pack_int64(value: int) -> bytes:
    """msgpack ``int 64`` (0xd3) regardless of magnitude.

    The Go peers decode ``props`` into ``map[string]interface{}`` and assert
    ``props["offset"].(int64)`` (deviceconnect) or ``.(int64)`` on ``status``
    / ``timeout`` (mender-cli); the Go encoder never compacts ints, while
    msgpack-python would pack ``0`` as a fixint that Go decodes as ``int8``.
    """
    return b"\xd3" + struct.pack(">q", value)


def _pack_props(props: Dict[str, Any]) -> bytes:
    """Pack the header properties with fixed-width ints (see ``_pack_int64``)."""
    items = list(props.items())
    n = len(items)
    if n < 16:
        out = bytes([0x80 | n])
    elif n < 0x10000:
        out = b"\xde" + struct.pack(">H", n)
    else:
        out = b"\xdf" + struct.pack(">I", n)
    for key, value in items:
        out += msgpack.packb(str(key), use_bin_type=True)
        if isinstance(value, bool) or not isinstance(value, int):
            out += msgpack.packb(value, use_bin_type=True, datetime=True)
        else:
            out += _pack_int64(value)
    return out


def encode(msg: ProtoMsg) -> bytes:
    """Serialize a ProtoMsg (msgpack, ``omitempty`` like the Go struct)."""
    hdr_items = [("proto", msgpack.packb(msg.proto))]
    if msg.typ:
        hdr_items.append(("typ", msgpack.packb(msg.typ, use_bin_type=True)))
    if msg.sid:
        hdr_items.append(("sid", msgpack.packb(msg.sid, use_bin_type=True)))
    if msg.props:
        hdr_items.append(("props", _pack_props(msg.props)))
    hdr = bytes([0x80 | len(hdr_items)]) + b"".join(
        msgpack.packb(k, use_bin_type=True) + v for k, v in hdr_items
    )
    frame = bytes([0x80 | (2 if msg.body else 1)])
    frame += msgpack.packb("hdr", use_bin_type=True) + hdr
    if msg.body:
        frame += msgpack.packb("body", use_bin_type=True)
        frame += msgpack.packb(msg.body, use_bin_type=True)
    return frame


def decode(data: bytes) -> ProtoMsg:
    """Parse a frame; raises ``ValueError`` on anything that is not a ProtoMsg."""
    try:
        frame = msgpack.unpackb(data, raw=False, timestamp=3)
    except Exception as e:  # msgpack raises several exception types
        raise ValueError(f"malformed msgpack frame: {e}")
    if not isinstance(frame, dict) or not isinstance(frame.get("hdr"), dict):
        raise ValueError("frame has no hdr")
    hdr = frame["hdr"]
    body = frame.get("body") or b""
    if isinstance(body, str):
        body = body.encode("utf-8")
    props = hdr.get("props") or {}
    if not isinstance(props, dict) or not isinstance(body, (bytes, bytearray)):
        raise ValueError("frame props must be a map and body bytes")
    try:
        return ProtoMsg(
            proto=int(hdr.get("proto", 0)),
            typ=str(hdr.get("typ") or ""),
            sid=str(hdr.get("sid") or ""),
            props=dict(props),
            body=bytes(body),
        )
    except (TypeError, ValueError) as e:
        raise ValueError(f"malformed frame header: {e}")


def pack_body(value: Any) -> bytes:
    """msgpack-encode a message body (Open/Accept/Error/FileInfo structs)."""
    return msgpack.packb(value, use_bin_type=True, datetime=True)


def unpack_body(body: bytes) -> Any:
    """Decode a msgpack message body; ``{}`` when empty."""
    if not body:
        return {}
    return msgpack.unpackb(body, raw=False, timestamp=3)


class DeviceConnectClient(BaseClient):
    """Opens the mender-connect websocket for a device."""

    async def connect(self, token: str) -> aiohttp.ClientWebSocketResponse:
        """Upgrade to the websocket; raises ``aiohttp.ClientError`` on failure.

        ``heartbeat=30`` makes aiohttp send its own pings and answer the
        backend's, mirroring mender-connect's 60 s ping wait.
        """
        await self._ensure_session()
        url = f"{self.server_url}{CONNECT_PATH}"
        return await self._session.ws_connect(
            url,
            headers={"Authorization": f"Bearer {token}"},
            protocols=(SUBPROTOCOL,),
            heartbeat=30,
            autoping=True,
            max_msg_size=4 * 1024 * 1024,
        )
