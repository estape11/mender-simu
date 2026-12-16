"""Tests for the Configure add-on (issue #74): config, parsing, client, flow."""

import io
import json
import tarfile

import pytest

from mender_simulator.client.deployments import Deployment
from mender_simulator.client.deviceconfig import DeviceConfigClient
from mender_simulator.client.exceptions import AuthenticationError
from mender_simulator.db.database import DatabaseManager
from mender_simulator.db.models import Device
from mender_simulator.simulation.configure import (
    CONFIGURE_VERSION_ATTR,
    ConfigurationError,
    initial_configuration,
    is_configuration_deployment,
    parse_configuration_artifact,
    read_artifact_header,
)
from mender_simulator.simulation.device_simulator import DeviceSimulator
from mender_simulator.simulation.profiles import IndustryProfile
from mender_simulator.simulation.system_simulator import SystemDeviceSimulator
from mender_simulator.utils.config import (
    AddonConfig,
    Config,
    IndustryConfig,
    ServerConfig,
    SimulatorConfig,
    _parse_addons,
    _validate_config,
)

from tests.test_client import FakeResponse, FakeSession
from tests.test_orchestrator import (
    FakeDB,
    FakeDeploymentsClient,
    FakeInventoryClient,
    make_system_config,
)

CONFIG_URI = (
    "https://hosted.mender.io/api/devices/v1/deployments/download/configuration/"
    "dep-1/tcu-4g-lte/dev-1?x-men-expire=2026-12-16T00:00:00Z&x-men-signature=abc"
)


def _tar(members, mode="w"):
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode=mode) as tar:
        for name, data in members:
            info = tarfile.TarInfo(name=name)
            info.size = len(data)
            tar.addfile(info, io.BytesIO(data))
    return buf.getvalue()


def build_configuration_artifact(
    configuration, update_type="mender-configure", gzip_header=True, meta=True
):
    """Minimal .mender artifact like the one deployments generates."""
    members = [
        ("headers/0000/type-info", json.dumps({"type": update_type}).encode()),
    ]
    if meta:
        members.append(("headers/0000/meta-data", json.dumps(configuration).encode()))
    header = _tar(members, "w:gz" if gzip_header else "w")
    header_name = "header.tar.gz" if gzip_header else "header.tar"
    return _tar(
        [
            ("version", b'{"format":"mender","version":3}'),
            (header_name, header),
            ("data/0000.tar", _tar([])),
        ]
    )


def make_standard_config(**sim_overrides):
    industry = IndustryConfig(
        name="automotive",
        enabled=True,
        count=1,
        bandwidth_kbps=1000,
        id_prefix="VIN",
        id_format="VIN-{serial}",
        inventory={"device_type": "tcu-4g-lte", "artifact_name": "v1"},
    )
    simulator = SimulatorConfig(**sim_overrides)
    simulator.addons.configure = AddonConfig(enabled=True)
    return Config(
        server=ServerConfig(url="https://srv", tenant_token="t", poll_interval=30),
        simulator=simulator,
        industries={"automotive": industry},
        error_messages=["boom"],
    )


# --------------------------------------------------------------------------- #
# Config                                                                      #
# --------------------------------------------------------------------------- #
class TestAddonsConfig:
    def test_defaults_are_off(self):
        addons = _parse_addons({})
        for name in ("configure", "monitor", "troubleshoot"):
            assert addons.get(name).enabled is False
            assert addons.get(name).applies_to("automotive") is False

    def test_enabled_without_industries_applies_to_all(self):
        addons = _parse_addons({"configure": {"enabled": True}})
        assert addons.configure.applies_to("automotive")
        assert addons.configure.applies_to("leo_satellite")

    def test_industries_filter_and_options(self):
        addons = _parse_addons(
            {"monitor": {"enabled": True, "industries": ["medical"], "foo": 1}}
        )
        assert addons.monitor.applies_to("medical")
        assert not addons.monitor.applies_to("automotive")
        assert addons.monitor.options == {"foo": 1}

    @pytest.mark.parametrize(
        "data",
        [
            "nope",
            {"bogus": {"enabled": True}},
            {"configure": "yes"},
            {"configure": {"enabled": True, "industries": "medical"}},
        ],
    )
    def test_invalid_addons_rejected(self, data):
        with pytest.raises(ValueError):
            _parse_addons(data)

    def test_unknown_industry_in_filter_rejected(self):
        config = make_standard_config()
        config.simulator.addons.configure.industries = ["retail"]
        with pytest.raises(ValueError, match="unknown industry retail"):
            _validate_config(config)

    def test_known_industry_in_filter_accepted(self):
        config = make_standard_config()
        config.simulator.addons.configure.industries = ["automotive"]
        _validate_config(config)


# --------------------------------------------------------------------------- #
# Artifact parsing                                                            #
# --------------------------------------------------------------------------- #
class TestConfigurationArtifact:
    def test_detects_configuration_uri(self):
        dep = Deployment("d", "configuration-1", CONFIG_URI, 0)
        assert is_configuration_deployment(dep)
        assert not is_configuration_deployment(
            Deployment("d", "v2", "https://s3/artifacts/abc?sig=1", 10)
        )

    @pytest.mark.parametrize("gzip_header", [True, False])
    def test_reads_type_and_meta_data(self, gzip_header):
        art = build_configuration_artifact(
            {"log_level": "debug", "retries": 3}, gzip_header=gzip_header
        )
        header = read_artifact_header(art)
        assert header.update_type == "mender-configure"
        assert header.meta_data == {"log_level": "debug", "retries": 3}
        assert parse_configuration_artifact(art) == {
            "log_level": "debug",
            "retries": "3",
        }

    def test_rejects_other_update_types(self):
        art = build_configuration_artifact({"a": "b"}, update_type="single-file")
        with pytest.raises(ConfigurationError, match="single-file"):
            parse_configuration_artifact(art)

    def test_missing_meta_data_is_empty_configuration(self):
        art = build_configuration_artifact({}, meta=False)
        assert parse_configuration_artifact(art) == {}

    def test_rejects_garbage_and_headerless_artifacts(self):
        with pytest.raises(ConfigurationError):
            read_artifact_header(b"not a tar")
        with pytest.raises(ConfigurationError, match="header.tar"):
            read_artifact_header(_tar([("version", b"{}")]))
        with pytest.raises(ConfigurationError, match="type-info"):
            read_artifact_header(_tar([("header.tar", _tar([]))]))


# --------------------------------------------------------------------------- #
# Initial configuration                                                       #
# --------------------------------------------------------------------------- #
class TestInitialConfiguration:
    def test_profile_defaults_are_strings(self):
        industry = make_standard_config().industries["automotive"]
        config = initial_configuration(industry, "automotive", 45)
        assert config["telemetry_interval"] == "45"
        assert config["ota_window"] == "02:00-04:00"
        assert all(isinstance(v, str) for v in config.values())

    def test_explicit_block_overrides_defaults(self):
        industry = make_standard_config().industries["automotive"]
        industry.extra_config["configuration"] = {"log_level": "debug", "n": 2}
        config = initial_configuration(industry, "automotive", 30)
        assert config["log_level"] == "debug"
        assert config["n"] == "2"

    def test_explicit_block_must_be_mapping(self):
        industry = make_standard_config().industries["automotive"]
        industry.extra_config["configuration"] = ["x"]
        with pytest.raises(ValueError):
            initial_configuration(industry, "automotive", 30)

    def test_unknown_profile_gets_common_keys(self):
        industry = make_standard_config().industries["automotive"]
        config = initial_configuration(industry, "something_new", 30)
        assert set(config) == {
            "log_level",
            "telemetry_interval",
            "ntp_server",
            "timezone",
        }


# --------------------------------------------------------------------------- #
# Client                                                                      #
# --------------------------------------------------------------------------- #
class TestDeviceConfigClient:
    @pytest.mark.asyncio
    async def test_report_puts_string_values(self):
        session = FakeSession(FakeResponse(204))
        client = DeviceConfigClient("https://srv/", session=session)
        ok = await client.report_configuration("jwt", {"a": 1, "b": "x"})
        assert ok is True
        call = session.last
        assert call.method == "put"
        assert call.url == "https://srv/api/devices/v1/deviceconfig/configuration"
        assert call.kwargs["json"] == {"a": "1", "b": "x"}
        assert call.kwargs["headers"]["Authorization"] == "Bearer jwt"

    @pytest.mark.asyncio
    async def test_report_401_raises(self):
        client = DeviceConfigClient(
            "https://srv", session=FakeSession(FakeResponse(401))
        )
        with pytest.raises(AuthenticationError):
            await client.report_configuration("jwt", {})

    @pytest.mark.asyncio
    async def test_report_500_is_false(self):
        client = DeviceConfigClient(
            "https://srv", session=FakeSession(FakeResponse(500, text="err"))
        )
        assert await client.report_configuration("jwt", {}) is False

    @pytest.mark.asyncio
    async def test_get_configuration(self):
        session = FakeSession(FakeResponse(200, json_data={"k": "v"}))
        client = DeviceConfigClient("https://srv", session=session)
        assert await client.get_configuration("jwt") == {"k": "v"}
        assert session.last.method == "get"
        client = DeviceConfigClient(
            "https://srv", session=FakeSession(FakeResponse(404))
        )
        assert await client.get_configuration("jwt") == {}


# --------------------------------------------------------------------------- #
# Device model / DB                                                           #
# --------------------------------------------------------------------------- #
class TestConfigDataPersistence:
    def test_roundtrip_and_old_rows(self):
        device = Device(
            device_id="D",
            identity_data={"mac": "a"},
            rsa_private_key="p",
            rsa_public_key="q",
            industry_profile="automotive",
            config_data={"a": "1"},
        )
        data = device.to_dict()
        assert json.loads(data["config_data"]) == {"a": "1"}
        assert Device.from_dict(data).config_data == {"a": "1"}
        data.pop("config_data")
        assert Device.from_dict(data).config_data == {}

    @pytest.mark.asyncio
    async def test_database_persists_config_data(self, temp_dir):
        db = DatabaseManager(str(temp_dir / "t.db"))
        await db.connect()
        device = Device(
            device_id="D",
            identity_data={"mac": "a"},
            rsa_private_key="p",
            rsa_public_key="q",
            industry_profile="automotive",
            config_data={"log_level": "info"},
        )
        await db.save_device(device)
        loaded = await db.get_device("D")
        await db.close()
        assert loaded.config_data == {"log_level": "info"}


# --------------------------------------------------------------------------- #
# Simulator flow                                                              #
# --------------------------------------------------------------------------- #
class FakeDeviceConfigClient:
    def __init__(self, ok=True):
        self.reports = []
        self.ok = ok

    async def report_configuration(self, token, configuration):
        self.reports.append((token, dict(configuration)))
        return self.ok

    async def close(self):
        pass


def make_standard_simulator(success_rate=1.0, configure=True):
    config = make_standard_config(success_rate=success_rate)
    config.simulator.addons.configure.enabled = configure
    profile = IndustryProfile(config.industries["automotive"])
    device = Device(
        device_id="VIN-000001",
        identity_data={"mac": "AA", "vin": "VIN-1"},
        rsa_private_key="p",
        rsa_public_key="q",
        industry_profile="automotive",
        inventory_data={"device_type": "tcu-4g-lte", "artifact_name": "tcu-v1"},
    )
    device.auth_token = "jwt"
    sim = DeviceSimulator(device, profile, config, db=FakeDB())
    sim.inventory_client = FakeInventoryClient()
    if configure:
        sim.deviceconfig_client = FakeDeviceConfigClient()
    return sim


class TestConfigureFlow:
    @pytest.fixture(autouse=True)
    def fast_sleep(self, monkeypatch):
        import mender_simulator.simulation.device_simulator as mod

        async def no_sleep(_):
            pass

        monkeypatch.setattr(mod.asyncio, "sleep", no_sleep)

    def test_update_modules_advertises_configure(self):
        assert make_standard_simulator()._inventory_extras()["update_modules"] == [
            "mender-configure",
            "rootfs-image",
        ]
        assert make_standard_simulator(configure=False)._inventory_extras()[
            "update_modules"
        ] == ["rootfs-image"]

    @pytest.mark.asyncio
    async def test_reports_initial_configuration_once_per_token(self):
        sim = make_standard_simulator()
        assert await sim._report_configuration() is True
        assert sim.device.config_data["ota_window"] == "02:00-04:00"
        assert len(sim.deviceconfig_client.reports) == 1
        # same JWT: not reported again
        assert await sim._report_configuration() is False
        # new JWT (re-auth): reported again
        sim.device.auth_token = "jwt2"
        assert await sim._report_configuration() is True
        assert sim.deviceconfig_client.reports[-1][0] == "jwt2"

    @pytest.mark.asyncio
    async def test_disabled_addon_reports_nothing(self):
        sim = make_standard_simulator(configure=False)
        assert sim.deviceconfig_client is None
        assert await sim._report_configuration() is False
        assert sim.device.config_data == {}

    @pytest.mark.asyncio
    async def test_configuration_deployment_success(self):
        sim = make_standard_simulator()
        sim.device.config_data = {"log_level": "info"}
        sim.deployments_client = FakeDeploymentsClient(
            build_configuration_artifact({"log_level": "debug", "k": "v"})
        )
        dep = Deployment("dep-1", "configuration-dep-1", CONFIG_URI, 0)
        await sim._process_deployment(dep)
        assert sim.deployments_client.statuses == [
            "downloading",
            "installing",
            "success",
        ]
        assert sim.device.config_data == {"log_level": "debug", "k": "v"}
        assert sim.device.inventory_data["artifact_name"] == "configuration-dep-1"
        assert (
            sim.device.inventory_data[CONFIGURE_VERSION_ATTR] == "configuration-dep-1"
        )
        assert sim.inventory_client.last_inventory["update_modules"] == [
            "mender-configure",
            "rootfs-image",
        ]
        assert sim.deviceconfig_client.reports[-1][1] == {
            "log_level": "debug",
            "k": "v",
        }
        assert sim.deployments_client.logs is None

    @pytest.mark.asyncio
    async def test_configuration_deployment_failure_keeps_config(self):
        sim = make_standard_simulator(success_rate=0.0)
        sim.device.config_data = {"log_level": "info"}
        sim.deployments_client = FakeDeploymentsClient(
            build_configuration_artifact({"log_level": "debug"})
        )
        await sim._process_deployment(
            Deployment("dep-1", "configuration-dep-1", CONFIG_URI, 0)
        )
        assert sim.deployments_client.statuses[-1] == "failure"
        assert sim.device.config_data == {"log_level": "info"}
        assert sim.device.inventory_data["artifact_name"] == "tcu-v1"
        assert sim.deviceconfig_client.reports == []
        assert any(
            "mender-configure" in log["message"] for log in sim.deployments_client.logs
        )

    @pytest.mark.asyncio
    async def test_wrong_update_type_is_failure(self):
        sim = make_standard_simulator()
        sim.deployments_client = FakeDeploymentsClient(
            build_configuration_artifact({"a": "b"}, update_type="rootfs-image")
        )
        await sim._process_deployment(
            Deployment("dep-1", "configuration-dep-1", CONFIG_URI, 0)
        )
        assert sim.deployments_client.statuses == ["downloading", "failure"]

    @pytest.mark.asyncio
    async def test_download_failure_is_failure(self):
        sim = make_standard_simulator()
        sim.deployments_client = FakeDeploymentsClient(None)
        await sim._process_deployment(
            Deployment("dep-1", "configuration-dep-1", CONFIG_URI, 0)
        )
        assert sim.deployments_client.statuses == ["downloading", "failure"]

    @pytest.mark.asyncio
    async def test_regular_deployment_untouched(self):
        sim = make_standard_simulator()
        sim.deployments_client = FakeDeploymentsClient(b"")
        await sim._process_deployment(Deployment("dep-2", "tcu-v2", "https://s3/x", 10))
        assert sim.deployments_client.statuses == [
            "downloading",
            "installing",
            "rebooting",
            "success",
        ]
        assert sim.device.inventory_data["artifact_name"] == "tcu-v2"

    @pytest.mark.asyncio
    async def test_check_deployment_declares_configure_provides(self):
        sim = make_standard_simulator()
        sim.device.inventory_data[CONFIGURE_VERSION_ATTR] = "configuration-dep-1"
        captured = {}

        class FakeDeps:
            async def check_for_deployment(self, token, provides):
                captured.update(provides)
                return None

        sim.deployments_client = FakeDeps()
        await sim._check_deployment()
        assert captured[CONFIGURE_VERSION_ATTR] == "configuration-dep-1"
        assert captured["artifact_name"] == "tcu-v1"


class TestConfigureOnSystems:
    @pytest.fixture(autouse=True)
    def fast_sleep(self, monkeypatch):
        import mender_simulator.simulation.device_simulator as mod

        async def no_sleep(_):
            pass

        monkeypatch.setattr(mod.asyncio, "sleep", no_sleep)

    def make_system(self):
        config = make_system_config()
        config.simulator.success_rate = 1.0  # deterministic: no random failure
        config.simulator.addons.configure = AddonConfig(enabled=True)
        profile = IndustryProfile(config.industries["system_core"])
        device = Device(
            device_id="SYS-system_core-000000",
            identity_data={"mac": "AA:BB", "system_id": "SYS-001"},
            rsa_private_key="priv",
            rsa_public_key="pub",
            industry_profile="system_core",
            inventory_data={"artifact_name": "system-core-v1"},
            components_data=profile.generate_components(0),
        )
        device.auth_token = "jwt"
        sim = SystemDeviceSimulator(device, profile, config, db=FakeDB())
        sim.inventory_client = FakeInventoryClient()
        sim.deviceconfig_client = FakeDeviceConfigClient()
        return sim

    def test_update_modules_include_configure(self):
        modules = self.make_system()._inventory_extras()["update_modules"]
        assert (
            "mender-configure" in modules and "mender-orchestrator-manifest" in modules
        )

    @pytest.mark.asyncio
    async def test_system_keeps_manifest_name_on_configuration_success(self):
        sim = self.make_system()
        sim.deployments_client = FakeDeploymentsClient(
            build_configuration_artifact({"watchdog_s": "10"})
        )
        await sim._process_deployment(
            Deployment("dep-1", "configuration-dep-1", CONFIG_URI, 0)
        )
        assert sim.deployments_client.statuses[-1] == "success"
        assert sim.device.config_data == {"watchdog_s": "10"}
        assert sim.device.inventory_data["artifact_name"] == "system-core-v1"
        assert (
            sim.device.inventory_data[CONFIGURE_VERSION_ATTR] == "configuration-dep-1"
        )
        assert sim.inventory_client.methods[-1] == "put"
