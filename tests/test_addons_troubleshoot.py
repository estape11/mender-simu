"""Tests for the Troubleshoot add-on (issue #68): codec, shell, VFS, session."""

import asyncio
from datetime import datetime, timezone

import pytest

from mender_simulator.client.deviceconnect import (
    CTRL_ACCEPT,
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
    PF_NEW,
    PROP_OFFSET,
    PROP_STATUS,
    PROTO_CONTROL,
    PROTO_FILE_TRANSFER,
    PROTO_FILE_TRANSFER_V2,
    PROTO_MENDER_CLIENT,
    PROTO_PORT_FORWARD,
    PROTO_SHELL,
    SHELL_DATA,
    SHELL_NEW,
    SHELL_PONG,
    SHELL_RESIZE,
    SHELL_STOP,
    STATUS_ERROR,
    STATUS_NORMAL,
    ProtoMsg,
    decode,
    encode,
    pack_body,
    unpack_body,
)
from mender_simulator.db.models import Device
from mender_simulator.simulation.connect_session import CHUNK_SIZE, ConnectSession
from mender_simulator.simulation.device_simulator import DeviceSimulator
from mender_simulator.simulation.profiles import IndustryProfile
from mender_simulator.simulation.shell import FakeShell
from mender_simulator.simulation.vfs import VirtualFS, build_device_fs
from mender_simulator.utils.config import AddonConfig, _validate_config

from tests.test_addons_configure import make_standard_config
from tests.test_orchestrator import FakeDB

INVENTORY = {
    "device_type": "tcu-4g-lte",
    "artifact_name": "tcu-4g-lte-v1",
    "rootfs-image.version": "tcu-4g-lte-v1",
    "kernel_version": "5.15.0-automotive",
    "hostname": "automotive-abc",
    "mem_total_kB": 2048000,
}


# --------------------------------------------------------------------------- #
# Codec                                                                       #
# --------------------------------------------------------------------------- #
class TestCodec:
    def test_roundtrip_omits_empty_fields(self):
        msg = ProtoMsg(PROTO_SHELL, SHELL_DATA, "sid-1", {PROP_STATUS: 1}, b"ls\r")
        data = encode(msg)
        assert decode(data) == msg
        bare = decode(encode(ProtoMsg(PROTO_CONTROL, CTRL_PING)))
        assert bare.typ == CTRL_PING and bare.sid == "" and bare.props == {}
        assert bare.body == b""
        raw = unpack_body(data)
        assert set(raw) == {"hdr", "body"} and "sid" in raw["hdr"]

    def test_int_props_are_fixed_width_int64(self):
        """Go asserts props["offset"].(int64): small ints must not be fixints."""
        data = encode(ProtoMsg(PROTO_FILE_TRANSFER_V2, FT_CHUNK, "s", {PROP_OFFSET: 0}))
        assert b"\xd3" + (0).to_bytes(8, "big") in data
        decoded = decode(data)
        assert decoded.props == {PROP_OFFSET: 0}
        many = encode(
            ProtoMsg(PROTO_SHELL, SHELL_DATA, "s", {f"k{i}": i for i in range(20)})
        )
        assert decode(many).props["k19"] == 19
        flags = decode(encode(ProtoMsg(PROTO_SHELL, "x", "s", {"b": True, "s": "str"})))
        assert flags.props == {"b": True, "s": "str"}

    def test_decode_rejects_garbage(self):
        with pytest.raises(ValueError):
            decode(b"\xc1not msgpack")
        with pytest.raises(ValueError):
            decode(pack_body({"nope": 1}))

    def test_body_with_datetime(self):
        body = pack_body(
            {"modtime": datetime(2026, 12, 16, 10, 0, 0, tzinfo=timezone.utc)}
        )
        assert unpack_body(body)["modtime"].year == 2026


# --------------------------------------------------------------------------- #
# Virtual filesystem                                                          #
# --------------------------------------------------------------------------- #
class TestVirtualFS:
    def test_normalize(self):
        assert VirtualFS.normalize("~") == "/root"
        assert VirtualFS.normalize("../etc/../etc/hostname", "/root") == "/etc/hostname"
        assert VirtualFS.normalize("mender", "/etc") == "/etc/mender"
        assert VirtualFS.normalize("/a//b/./c/") == "/a/b/c"

    def test_write_read_list_remove(self):
        fs = VirtualFS()
        fs.write("/data/app/config.txt", b"x=1\n")
        assert fs.read("/data/app/config.txt") == b"x=1\n"
        assert fs.is_dir("/data/app") and fs.listdir("/data") == ["app"]
        with pytest.raises(IsADirectoryError):
            fs.read("/data")
        with pytest.raises(FileNotFoundError):
            fs.read("/nope")
        with pytest.raises(OSError):
            fs.remove("/data")
        fs.remove("/data/app/config.txt")
        assert not fs.exists("/data/app/config.txt")

    def test_device_image_has_mender_files_without_secrets(self):
        fs = build_device_fs(
            "automotive-abc",
            INVENTORY,
            "https://hosted.mender.io",
            components={"gw-1": {"component_type": "gateway", "version": "gw-v1"}},
            config_data={"log_level": "info"},
            monitor_checks=[{"name": "can-bus", "type": "log", "status": "enabled"}],
            identity={"mac": "AA", "vin": "VIN-1"},
        )
        conf = fs.read("/etc/mender/mender.conf").decode()
        assert "hosted.mender.io" in conf and "redacted" in conf
        assert fs.read("/var/lib/mender/device_type") == b"device_type=tcu-4g-lte\n"
        assert b"artifact_name=tcu-4g-lte-v1" in fs.read("/etc/mender/artifact_info")
        assert fs.exists("/data/mender-orchestrator/components/gw-1.json")
        assert b"log_level" in fs.read("/var/lib/mender-configure/device-config.json")
        assert fs.exists("/etc/mender-monitor/monitor.d/available/log_can-bus.sh")
        assert b"VIN-1" in fs.read("/var/lib/mender/identity.json")
        assert fs.get("/usr/share/mender/modules/v3/rootfs-image").mode == 0o755


# --------------------------------------------------------------------------- #
# Fake shell                                                                  #
# --------------------------------------------------------------------------- #
def make_shell(**kwargs):
    fs = build_device_fs("automotive-abc", INVENTORY, "https://hosted.mender.io")
    return FakeShell("automotive-abc", INVENTORY, fs, **kwargs)


class TestFakeShell:
    def test_banner_and_prompt(self):
        shell = make_shell()
        banner = shell.banner().decode()
        assert "automotive-abc" in banner and banner.endswith("root@automotive-abc:~# ")

    def test_echo_backspace_and_enter(self):
        shell = make_shell()
        out = shell.feed(b"hostnamx\x7fe\r").decode()
        assert out.startswith("hostnamx\b \be\r\n")
        assert "automotive-abc\r\n" in out
        assert out.endswith("root@automotive-abc:~# ")

    def test_unknown_command_and_ctrl_c(self):
        shell = make_shell()
        assert "-sh: frobnicate: not found" in shell.feed(b"frobnicate\r").decode()
        out = shell.feed(b"partial\x03").decode()
        assert out.endswith("^C\r\nroot@automotive-abc:~# ")
        assert shell.feed(b"\x1b[A\x1b[B").decode() == ""  # arrows swallowed

    def test_exit_and_ctrl_d(self):
        shell = make_shell()
        assert not shell.exited
        assert "logout" in shell.feed(b"exit\r").decode()
        assert shell.exited
        shell = make_shell()
        shell.feed(b"\x04")
        assert shell.exited

    def test_files_and_navigation(self):
        shell = make_shell()
        assert "mender.conf" in shell.run("ls /etc/mender")
        assert "ServerURL" in shell.run("cat /etc/mender/mender.conf")
        assert "redacted" in shell.run("grep Tenant /etc/mender/mender.conf")
        assert shell.run("cd /etc/mender") == ""
        assert shell.prompt == "root@automotive-abc:/etc/mender# "
        assert shell.run("pwd") == "/etc/mender\r\n"
        assert "No such file" in shell.run("cat /nope")
        assert "Is a directory" in shell.run("cat /etc")
        assert "drwxr-xr-x" in shell.run("ls -l /")
        assert shell.run("head -n 1 /etc/os-release").startswith("NAME=")
        assert shell.run("tail -1 /etc/hostname") == "automotive-abc\r\n"

    def test_system_commands_use_inventory(self):
        shell = make_shell()
        assert "5.15.0-automotive" in shell.run("uname -a")
        assert "up " in shell.run("uptime")
        assert "Mem:" in shell.run("free -m")
        assert "/data" in shell.run("df -h")
        assert "mender-connect" in shell.run("ps")
        assert "active (running)" in shell.run("systemctl status mender-updated")
        assert "could not be found" in shell.run("systemctl status nginx")
        assert "Installed artifact: tcu-4g-lte-v1" in shell.run(
            "journalctl -u mender-updated -n 8"
        )
        assert "help" in shell.run("help")

    def test_mender_commands_and_callbacks(self):
        calls = []
        shell = make_shell(
            on_check_update=lambda: calls.append("check"),
            on_send_inventory=lambda: calls.append("inv"),
        )
        assert shell.run("mender-update show-artifact") == "tcu-4g-lte-v1\r\n"
        assert "rootfs-image.version=tcu-4g-lte-v1" in shell.run(
            "mender-update show-provides"
        )
        assert "Forcing update check" in shell.run("mender-update check-update")
        assert "Forcing inventory" in shell.run("mender-update send-inventory")
        assert calls == ["check", "inv"]
        assert "not a System" in shell.run("mender-orchestrator show")

    def test_orchestrator_show_lists_components(self):
        fs = build_device_fs("sys-1", INVENTORY, "https://srv")
        shell = FakeShell(
            "sys-1",
            {**INVENTORY, "artifact_name": "system-core-v1"},
            fs,
            components={"GW-1": {"component_type": "gateway", "version": "gw-v1"}},
        )
        out = shell.run("mender-orchestrator show")
        assert "GW-1" in out and "gw-v1" in out and "system-core-v1" in out


# --------------------------------------------------------------------------- #
# Connect session                                                             #
# --------------------------------------------------------------------------- #
class FakeWS:
    def __init__(self):
        self.sent = []
        self.closed = False

    async def send_bytes(self, data):
        self.sent.append(decode(data))

    async def close(self):
        self.closed = True


def make_session(**kwargs):
    calls = []
    session = ConnectSession(
        device_id="VIN-automotive-000000",
        hostname="automotive-abc",
        client=None,
        token_getter=lambda: "jwt",
        fs_builder=lambda: build_device_fs("automotive-abc", INVENTORY, "https://srv"),
        inventory_getter=lambda: INVENTORY,
        components_getter=lambda: {},
        on_check_update=lambda: calls.append("check"),
        on_send_inventory=lambda: calls.append("inv"),
        **kwargs,
    )
    session.ws = FakeWS()
    session.calls = calls
    return session


@pytest.fixture
async def session():
    s = make_session()
    yield s
    await s.close_sessions()


class TestConnectSessionControl:
    @pytest.mark.asyncio
    async def test_ping_pong(self, session):
        replies = await session.handle(ProtoMsg(PROTO_CONTROL, CTRL_PING, "s1"))
        assert [(r.proto, r.typ, r.sid) for r in replies] == [
            (PROTO_CONTROL, CTRL_PONG, "s1")
        ]
        assert session.ws.sent == replies

    @pytest.mark.asyncio
    async def test_open_accepts_version_1_with_file_transfer_v2(self, session):
        msg = ProtoMsg(PROTO_CONTROL, CTRL_OPEN, "s1", {}, pack_body({"versions": [1]}))
        (reply,) = await session.handle(msg)
        assert reply.typ == CTRL_ACCEPT
        body = unpack_body(reply.body)
        assert body["version"] == 1
        assert set(body["protocols"]) == {
            PROTO_SHELL,
            PROTO_MENDER_CLIENT,
            PROTO_FILE_TRANSFER_V2,
        }

    @pytest.mark.asyncio
    async def test_open_without_file_transfer(self):
        session = make_session(file_transfer=False)
        (reply,) = await session.handle(
            ProtoMsg(PROTO_CONTROL, CTRL_OPEN, "s1", {}, pack_body({"versions": [1]}))
        )
        assert PROTO_FILE_TRANSFER_V2 not in unpack_body(reply.body)["protocols"]

    @pytest.mark.asyncio
    async def test_open_rejects_other_versions(self, session):
        (reply,) = await session.handle(
            ProtoMsg(PROTO_CONTROL, CTRL_OPEN, "s1", {}, pack_body({"versions": [2]}))
        )
        assert reply.typ == CTRL_ERROR and unpack_body(reply.body)["close"] is True

    @pytest.mark.asyncio
    async def test_unknown_protocol_and_port_forward(self, session):
        (reply,) = await session.handle(ProtoMsg(99, "x", "s1"))
        assert reply.proto == PROTO_CONTROL and reply.typ == CTRL_ERROR
        (reply,) = await session.handle(ProtoMsg(PROTO_PORT_FORWARD, PF_NEW, "s2"))
        assert (
            reply.typ == FT_ERROR and "not supported" in unpack_body(reply.body)["err"]
        )


class TestConnectSessionShell:
    @pytest.mark.asyncio
    async def test_shell_lifecycle(self, session):
        new = ProtoMsg(
            PROTO_SHELL,
            SHELL_NEW,
            "s1",
            {"terminal_width": 120, "terminal_height": 40, "user_id": "u-1"},
        )
        replies = await session.handle(new)
        assert [r.typ for r in replies] == [SHELL_NEW, SHELL_DATA]
        assert replies[0].props[PROP_STATUS] == STATUS_NORMAL
        assert replies[0].body == b"Shell started"
        assert b"root@automotive-abc:~# " in replies[1].body
        assert session.shells["s1"].shell.width == 120
        assert session.shells["s1"].user_id == "u-1"

        replies = await session.handle(
            ProtoMsg(PROTO_SHELL, SHELL_DATA, "s1", {}, b"hostname\r")
        )
        assert len(replies) == 1 and b"automotive-abc\r\n" in replies[0].body

        await session.handle(
            ProtoMsg(
                PROTO_SHELL,
                SHELL_RESIZE,
                "s1",
                {"terminal_width": 80, "terminal_height": 24},
            )
        )
        assert session.shells["s1"].shell.width == 80
        assert await session.handle(ProtoMsg(PROTO_SHELL, SHELL_PONG, "s1")) == []

        (reply,) = await session.handle(ProtoMsg(PROTO_SHELL, SHELL_STOP, "s1"))
        assert reply.typ == SHELL_STOP and reply.props[PROP_STATUS] == STATUS_NORMAL
        assert session.shells == {}

    @pytest.mark.asyncio
    async def test_exit_sends_stop(self, session):
        await session.handle(ProtoMsg(PROTO_SHELL, SHELL_NEW, "s1"))
        replies = await session.handle(
            ProtoMsg(PROTO_SHELL, SHELL_DATA, "s1", {}, b"exit\r")
        )
        assert [r.typ for r in replies] == [SHELL_DATA, SHELL_STOP]
        assert "s1" not in session.shells

    @pytest.mark.asyncio
    async def test_max_shells_and_unknown_session(self, session):
        await session.handle(ProtoMsg(PROTO_SHELL, SHELL_NEW, "s1"))
        (reply,) = await session.handle(ProtoMsg(PROTO_SHELL, SHELL_NEW, "s2"))
        assert reply.typ == SHELL_NEW and reply.props[PROP_STATUS] == STATUS_ERROR
        (reply,) = await session.handle(
            ProtoMsg(PROTO_SHELL, SHELL_DATA, "s9", {}, b"x")
        )
        assert reply.props[PROP_STATUS] == STATUS_ERROR
        (reply,) = await session.handle(ProtoMsg(PROTO_SHELL, SHELL_STOP, "s9"))
        assert reply.props[PROP_STATUS] == STATUS_ERROR

    @pytest.mark.asyncio
    async def test_new_without_sid_gets_one(self, session):
        replies = await session.handle(ProtoMsg(PROTO_SHELL, SHELL_NEW))
        assert replies[0].sid and replies[0].sid in session.shells

    @pytest.mark.asyncio
    async def test_check_update_from_shell_and_mender_client(self, session):
        await session.handle(ProtoMsg(PROTO_SHELL, SHELL_NEW, "s1"))
        await session.handle(
            ProtoMsg(PROTO_SHELL, SHELL_DATA, "s1", {}, b"mender-update check-update\r")
        )
        (reply,) = await session.handle(
            ProtoMsg(PROTO_MENDER_CLIENT, MC_CHECK_UPDATE, "m1")
        )
        assert (
            reply.typ == MC_CHECK_UPDATE and reply.props[PROP_STATUS] == STATUS_NORMAL
        )
        assert session.calls == ["check", "check"]
        (reply,) = await session.handle(ProtoMsg(PROTO_MENDER_CLIENT, "bogus", "m1"))
        assert reply.props[PROP_STATUS] == STATUS_ERROR


class TestConnectSessionFileTransfer:
    @pytest.mark.asyncio
    async def test_stat_and_download(self, session):
        req = pack_body({"path": "/etc/mender/mender.conf"})
        (info,) = await session.handle(
            ProtoMsg(PROTO_FILE_TRANSFER_V2, FT_STAT, "f1", {}, req)
        )
        assert info.typ == FT_FILE_INFO
        body = unpack_body(info.body)
        assert body["path"] == "/etc/mender/mender.conf" and body["size"] > 0
        assert body["uid"] == 0 and body["mode"] & 0o777 == 0o644
        assert isinstance(body["modtime"], datetime)

        chunks = await session.handle(
            ProtoMsg(PROTO_FILE_TRANSFER_V2, FT_GET, "f1", {}, req)
        )
        assert [c.typ for c in chunks] == [FT_CHUNK, FT_CHUNK]
        assert chunks[0].props[PROP_OFFSET] == 0 and chunks[-1].body == b""
        assert chunks[-1].props[PROP_OFFSET] == len(chunks[0].body) == body["size"]
        assert b"redacted" in chunks[0].body

    @pytest.mark.asyncio
    async def test_download_is_chunked(self, session):
        session.fs.write("/data/big.bin", bytes(CHUNK_SIZE * 2 + 10))
        chunks = await session.handle(
            ProtoMsg(
                PROTO_FILE_TRANSFER_V2,
                FT_GET,
                "f1",
                {},
                pack_body({"path": "/data/big.bin"}),
            )
        )
        assert [c.props[PROP_OFFSET] for c in chunks] == [
            0,
            CHUNK_SIZE,
            2 * CHUNK_SIZE,
            2 * CHUNK_SIZE + 10,
        ]
        assert sum(len(c.body) for c in chunks) == CHUNK_SIZE * 2 + 10

    @pytest.mark.asyncio
    async def test_errors(self, session):
        for typ in (FT_STAT, FT_GET):
            (err,) = await session.handle(
                ProtoMsg(
                    PROTO_FILE_TRANSFER_V2, typ, "f1", {}, pack_body({"path": "/nope"})
                )
            )
            assert err.typ == FT_ERROR and unpack_body(err.body)["msgtype"] == typ
        (err,) = await session.handle(
            ProtoMsg(
                PROTO_FILE_TRANSFER_V2, FT_GET, "f1", {}, pack_body({"path": "/etc"})
            )
        )
        assert "directory" in unpack_body(err.body)["err"]
        (err,) = await session.handle(
            ProtoMsg(PROTO_FILE_TRANSFER_V2, FT_GET, "f1", {}, b"\xc1")
        )
        assert err.typ == FT_ERROR
        (err,) = await session.handle(
            ProtoMsg(PROTO_FILE_TRANSFER_V2, FT_CHUNK, "f1", {PROP_OFFSET: 0}, b"x")
        )
        assert "no file transfer" in unpack_body(err.body)["err"]

    @pytest.mark.asyncio
    async def test_upload_v2_acks_once_at_the_end(self, session):
        put = pack_body({"path": "/data/uploaded.txt", "size": 6, "mode": 0o600})
        assert (
            await session.handle(
                ProtoMsg(PROTO_FILE_TRANSFER_V2, FT_PUT, "f2", {}, put)
            )
            == []
        )
        assert (
            await session.handle(
                ProtoMsg(
                    PROTO_FILE_TRANSFER_V2, FT_CHUNK, "f2", {PROP_OFFSET: 0}, b"hel"
                )
            )
            == []
        )
        assert (
            await session.handle(
                ProtoMsg(
                    PROTO_FILE_TRANSFER_V2, FT_CHUNK, "f2", {PROP_OFFSET: 3}, b"lo\n"
                )
            )
            == []
        )
        (ack,) = await session.handle(
            ProtoMsg(PROTO_FILE_TRANSFER_V2, FT_CHUNK, "f2", {PROP_OFFSET: 6})
        )
        assert ack.typ == FT_ACK and ack.props[PROP_OFFSET] == 6
        assert session.fs.read("/data/uploaded.txt") == b"hello\n"
        assert session.fs.get("/data/uploaded.txt").mode == 0o600
        assert session.uploads == {}

    @pytest.mark.asyncio
    async def test_upload_v1_acks_request_first(self, session):
        put = pack_body({"path": "/data/v1.txt"})
        (ack,) = await session.handle(
            ProtoMsg(PROTO_FILE_TRANSFER, FT_PUT, "f3", {}, put)
        )
        assert ack.typ == FT_ACK and ack.props[PROP_OFFSET] == 0
        (err,) = await session.handle(
            ProtoMsg(PROTO_FILE_TRANSFER, FT_CHUNK, "f3", {PROP_OFFSET: 5}, b"x")
        )
        assert err.typ == FT_ERROR and "offset" in unpack_body(err.body)["err"]
        assert "f3" not in session.uploads

    @pytest.mark.asyncio
    async def test_disabled_file_transfer(self):
        session = make_session(file_transfer=False)
        (err,) = await session.handle(
            ProtoMsg(
                PROTO_FILE_TRANSFER_V2, FT_STAT, "f1", {}, pack_body({"path": "/etc"})
            )
        )
        assert "disabled" in unpack_body(err.body)["err"]


# --------------------------------------------------------------------------- #
# Simulator / orchestrator integration                                        #
# --------------------------------------------------------------------------- #
def make_connect_simulator(**options):
    config = make_standard_config()
    config.simulator.addons.configure.enabled = False
    config.simulator.addons.troubleshoot = AddonConfig(enabled=True, options=options)
    profile = IndustryProfile(config.industries["automotive"])
    device = Device(
        device_id="VIN-automotive-000000",
        identity_data={"mac": "AA", "vin": "VIN-1"},
        rsa_private_key="p",
        rsa_public_key="q",
        industry_profile="automotive",
        inventory_data=dict(INVENTORY),
    )
    device.auth_token = "jwt"
    return DeviceSimulator(device, profile, config, db=FakeDB())


class TestTroubleshootIntegration:
    def test_simulator_builds_session_and_vfs(self):
        sim = make_connect_simulator(file_transfer=False, max_shells=2)
        assert sim.connect_enabled and sim.deviceconnect_client is not None
        session = sim._build_connect_session()
        assert session.file_transfer is False and session.max_shells == 2
        fs = session.fs
        assert b"tcu-4g-lte" in fs.read("/var/lib/mender/device_type")
        assert session.inventory_getter()["update_modules"] == ["rootfs-image"]

    def test_disabled_addon(self):
        config = make_standard_config()
        config.simulator.addons.configure.enabled = False
        profile = IndustryProfile(config.industries["automotive"])
        device = Device(
            device_id="D",
            identity_data={"mac": "AA"},
            rsa_private_key="p",
            rsa_public_key="q",
            industry_profile="automotive",
        )
        sim = DeviceSimulator(device, profile, config, db=FakeDB())
        assert not sim.connect_enabled and sim.deviceconnect_client is None

    def test_max_devices_cap(self):
        from mender_simulator.main import FleetOrchestrator

        sims = [make_connect_simulator(max_devices=2) for _ in range(4)]
        orchestrator = FleetOrchestrator(sims[0].config)
        orchestrator.simulators = sims
        orchestrator._apply_connect_cap()
        assert [s.connect_enabled for s in sims] == [True, True, False, False]

    @pytest.mark.asyncio
    async def test_force_poll_wired_to_check_update(self):
        sim = make_connect_simulator()
        session = sim._build_connect_session()
        session.ws = FakeWS()
        await session.handle(ProtoMsg(PROTO_MENDER_CLIENT, MC_CHECK_UPDATE, "m1"))
        assert sim._force_poll_event.is_set()

    @pytest.mark.parametrize(
        "options",
        [
            {"max_devices": 0},
            {"max_shells": "2"},
            {"reconnect_max_s": 0},
            {"file_transfer": "no"},
        ],
    )
    def test_invalid_options(self, options):
        config = make_standard_config()
        config.simulator.addons.troubleshoot = AddonConfig(
            enabled=True, options=options
        )
        with pytest.raises(ValueError):
            _validate_config(config)

    def test_valid_options(self):
        config = make_standard_config()
        config.simulator.addons.troubleshoot = AddonConfig(
            enabled=True,
            options={
                "max_devices": 10,
                "max_shells": 2,
                "reconnect_max_s": 30,
                "file_transfer": True,
            },
        )
        _validate_config(config)


class TestRunLoop:
    @pytest.mark.asyncio
    async def test_run_reconnects_after_close(self, monkeypatch):
        """connect() fails once, then serves two frames and closes; run() retries."""
        import aiohttp

        from mender_simulator.simulation import connect_session as mod

        class Frame:
            def __init__(self, type_, data=b""):
                self.type, self.data = type_, data

        class ServedWS(FakeWS):
            def __init__(self, frames):
                super().__init__()
                self.frames = frames

            def __aiter__(self):
                return self

            async def __anext__(self):
                if not self.frames:
                    raise StopAsyncIteration
                return self.frames.pop(0)

        attempts = []

        class Client:
            async def connect(self, token):
                attempts.append(token)
                if len(attempts) == 1:
                    raise aiohttp.ClientError("boom")
                return ServedWS(
                    [
                        Frame(
                            aiohttp.WSMsgType.BINARY,
                            encode(ProtoMsg(PROTO_CONTROL, CTRL_PING, "x")),
                        ),
                        Frame(aiohttp.WSMsgType.BINARY, b"garbage"),
                        Frame(aiohttp.WSMsgType.CLOSE),
                    ]
                )

        real_sleep = asyncio.sleep

        async def no_sleep(_):
            await real_sleep(0)  # yield, but never wait

        monkeypatch.setattr(mod.asyncio, "sleep", no_sleep)
        session = make_session()
        session.client = Client()
        task = asyncio.create_task(session.run())
        for _ in range(50):
            await real_sleep(0)
            if session.connections >= 2:
                break
        await session.stop()
        task.cancel()
        try:
            await task
        except asyncio.CancelledError:
            pass
        assert len(attempts) >= 3 and session.connections >= 2


# --------------------------------------------------------------------------- #
# Audit fixes (review of PR #78)                                              #
# --------------------------------------------------------------------------- #
class TestAuditFixes:
    def test_bad_line_counts_do_not_raise(self):
        shell = make_shell()
        assert "invalid number of lines" in shell.run("head -n foo /etc/hostname")
        assert "invalid number of lines" in shell.run("tail -nabc /etc/hostname")
        assert "invalid number of lines" in shell.run("journalctl -n x")
        assert shell.run("head -n 1 /etc/hostname") == "automotive-abc\r\n"
        assert not shell.exited

    def test_mender_conf_is_valid_json(self):
        import json

        fs = build_device_fs("h", INVENTORY, "https://srv")
        assert (
            json.loads(fs.read("/etc/mender/mender.conf"))["ServerURL"] == "https://srv"
        )

    def test_decode_raises_value_error_for_bad_shapes(self):
        for frame in (
            {"hdr": {"proto": 1, "props": [1]}},
            {"hdr": {"proto": "x"}},
            {"hdr": {"proto": 1}, "body": 3},
        ):
            with pytest.raises(ValueError):
                decode(pack_body(frame))

    @pytest.mark.asyncio
    async def test_malformed_bodies_get_error_replies(self, session):
        (err,) = await session.handle(
            ProtoMsg(PROTO_FILE_TRANSFER_V2, FT_GET, "f1", {}, pack_body(["/etc"]))
        )
        assert err.typ == FT_ERROR
        (err,) = await session.handle(
            ProtoMsg(PROTO_CONTROL, CTRL_OPEN, "s1", {}, pack_body({"versions": 1}))
        )
        assert err.typ == CTRL_ERROR

    @pytest.mark.asyncio
    async def test_upload_through_a_file_is_rejected(self, session):
        put = pack_body({"path": "/etc/hostname/x.txt"})
        (err,) = await session.handle(
            ProtoMsg(PROTO_FILE_TRANSFER_V2, FT_PUT, "f2", {}, put)
        )
        assert err.typ == FT_ERROR and "not a directory" in unpack_body(err.body)["err"]
        assert "f2" not in session.uploads

    @pytest.mark.asyncio
    async def test_upload_size_cap(self, session):
        from mender_simulator.simulation.connect_session import MAX_UPLOAD_BYTES

        put = pack_body({"path": "/data/huge", "size": MAX_UPLOAD_BYTES + 1})
        (err,) = await session.handle(
            ProtoMsg(PROTO_FILE_TRANSFER_V2, FT_PUT, "f3", {}, put)
        )
        assert "too large" in unpack_body(err.body)["err"]
        put = pack_body({"path": "/data/huge2"})
        await session.handle(ProtoMsg(PROTO_FILE_TRANSFER_V2, FT_PUT, "f4", {}, put))
        session.uploads["f4"].buffer.extend(bytes(MAX_UPLOAD_BYTES))
        (err,) = await session.handle(
            ProtoMsg(
                PROTO_FILE_TRANSFER_V2,
                FT_CHUNK,
                "f4",
                {PROP_OFFSET: MAX_UPLOAD_BYTES},
                b"x",
            )
        )
        assert (
            "too large" in unpack_body(err.body)["err"] and "f4" not in session.uploads
        )

    @pytest.mark.asyncio
    async def test_handler_exception_does_not_kill_serve(self, session, monkeypatch):
        import aiohttp

        class Frame:
            def __init__(self, type_, data=b""):
                self.type, self.data = type_, data

        class WS(FakeWS):
            def __init__(self, frames):
                super().__init__()
                self.frames = frames

            def __aiter__(self):
                return self

            async def __anext__(self):
                if not self.frames:
                    raise StopAsyncIteration
                return self.frames.pop(0)

        def boom(msg):
            raise RuntimeError("kaboom")

        monkeypatch.setattr(session, "_handle_control", boom)
        ws = WS(
            [
                Frame(
                    aiohttp.WSMsgType.BINARY,
                    encode(ProtoMsg(PROTO_CONTROL, CTRL_PING, "x")),
                ),
                Frame(
                    aiohttp.WSMsgType.BINARY,
                    encode(ProtoMsg(PROTO_SHELL, SHELL_NEW, "s1")),
                ),
            ]
        )
        session.ws = ws
        await session._serve(ws)
        assert [m.typ for m in ws.sent] == [CTRL_ERROR, SHELL_NEW, SHELL_DATA]

    @pytest.mark.asyncio
    async def test_send_on_closed_ws_is_silent(self, session):
        session.ws.closed = True
        await session.send(ProtoMsg(PROTO_CONTROL, CTRL_PONG, "x"))
        assert session.ws.sent == []

    def test_shell_inventory_has_no_telemetry_side_effects(self):
        sim = make_connect_simulator()
        before = dict(sim.device.inventory_data)
        inv = sim._shell_inventory()
        assert inv["update_modules"] == ["rootfs-image"]
        assert sim.device.inventory_data == before
