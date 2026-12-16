"""Tests for the Monitor add-on (issue #75): checks, engine, client, flow."""

import random

import pytest

from mender_simulator.client.devicemonitor import DeviceMonitorClient, MAX_ITEMS
from mender_simulator.client.exceptions import AuthenticationError
from mender_simulator.db.models import Device
from mender_simulator.simulation.device_simulator import DeviceSimulator
from mender_simulator.simulation.monitor import (
    LEVEL_CRITICAL,
    LEVEL_OK,
    TYPE_DBUS,
    TYPE_LOG,
    TYPE_SERVICE,
    MonitorCheck,
    MonitorEngine,
    build_alert,
    checks_for_profile,
)
from mender_simulator.simulation.profiles import IndustryProfile
from mender_simulator.utils.config import AddonConfig, _validate_config

from tests.test_addons_configure import make_standard_config
from tests.test_client import FakeResponse, FakeSession
from tests.test_orchestrator import FakeDB, FakeInventoryClient

SVC = MonitorCheck("telematics-agent", TYPE_SERVICE)
LOG = MonitorCheck(
    "can-bus", TYPE_LOG, {"pattern": "bus-off", "file": "/var/log/can.log"}
)
DBUS = MonitorCheck("mender-auth-dbus", TYPE_DBUS, {"watch": "x"})


class TestChecks:
    def test_every_profile_has_common_plus_two_checks(self):
        for key in ("automotive", "aerospace_system", "naval_aircraft", "navair_lab"):
            checks = checks_for_profile(key)
            names = [c.name for c in checks]
            assert names[:2] == ["mender-connect", "mender-auth-dbus"]
            assert len(checks) == 4
            assert {c.type for c in checks[2:]} == {TYPE_SERVICE, TYPE_LOG}

    def test_unknown_profile_gets_common_checks(self):
        assert [c.name for c in checks_for_profile("nope")] == [
            "mender-connect",
            "mender-auth-dbus",
        ]

    def test_config_payload_shape(self):
        entry = SVC.as_config()
        assert entry == {
            "name": "telematics-agent",
            "type": "service",
            "status": "enabled",
        }


class TestAlerts:
    def test_service_alert_critical_and_ok(self):
        crit = build_alert(SVC, True, timestamp="2026-12-16T10:00:00Z")
        assert crit["level"] == LEVEL_CRITICAL
        assert crit["timestamp"] == "2026-12-16T10:00:00Z"
        assert crit["subject"]["name"] == "telematics-agent"
        assert crit["subject"]["type"] == TYPE_SERVICE
        assert crit["subject"]["status"] == "not-running"
        ok = build_alert(SVC, False)
        assert ok["level"] == LEVEL_OK and ok["subject"]["status"] == "running"
        assert ok["timestamp"].endswith("Z")

    def test_log_alert_has_context_lines(self):
        crit = build_alert(LOG, True, timestamp="2026-12-16T10:00:00Z", first_line=10)
        details = crit["subject"]["details"]
        assert details["log_pattern"] == "bus-off"
        assert details["log_file_path"] == "/var/log/can.log"
        assert [ln["line_number"] for ln in details["lines_before"]] == [10, 11, 12]
        assert details["line_matching"]["line_number"] == 13
        assert "BUS-OFF" in details["line_matching"]["data"]
        assert [ln["line_number"] for ln in details["lines_after"]] == [14, 15]
        assert crit["subject"]["status"] == "matched"
        ok = build_alert(LOG, False)
        assert "lines_before" not in ok["subject"]["details"]

    def test_dbus_alert(self):
        assert build_alert(DBUS, True)["subject"]["type"] == TYPE_DBUS

    def test_required_fields_present(self):
        for check in (SVC, LOG, DBUS):
            for critical in (True, False):
                alert = build_alert(check, critical)
                assert set(alert) == {"name", "level", "timestamp", "subject"}
                assert {"name", "type", "status"} <= set(alert["subject"])


class TestMonitorEngine:
    def test_quiet_by_default(self):
        engine = MonitorEngine([SVC, LOG, DBUS])
        assert engine.config_payload()[0]["name"] == "telematics-agent"
        assert engine.tick() == []
        assert engine.status == LEVEL_OK

    def test_scheduled_incident_fires_and_recovers(self):
        engine = MonitorEngine(
            [SVC, LOG],
            recovery_polls=2,
            scheduled=[{"check": "can-bus", "after_polls": 2, "times": 1}],
        )
        assert engine.tick() == []
        alerts = engine.tick()
        assert [a["level"] for a in alerts] == [LEVEL_CRITICAL]
        assert alerts[0]["subject"]["name"] == "can-bus"
        assert engine.status == LEVEL_CRITICAL
        assert engine.tick() == []  # 1 poll left
        alerts = engine.tick()
        assert [a["level"] for a in alerts] == [LEVEL_OK]
        assert engine.status == LEVEL_OK
        # budget spent: never again
        for _ in range(10):
            assert engine.tick() == []

    def test_scheduled_incident_repeats_with_times(self):
        engine = MonitorEngine(
            [SVC],
            recovery_polls=1,
            scheduled=[{"check": "telematics-agent", "after_polls": 1, "times": 2}],
        )
        levels = [[a["level"] for a in engine.tick()] for _ in range(8)]
        assert levels[0] == [LEVEL_CRITICAL]
        assert sum(1 for lv in levels if lv == [LEVEL_CRITICAL]) == 2
        assert sum(1 for lv in levels if lv == [LEVEL_OK]) == 2

    def test_scheduled_unknown_check_ignored(self):
        engine = MonitorEngine([SVC], scheduled=[{"check": "ghost", "after_polls": 1}])
        assert engine.tick() == []

    def test_random_incidents_skip_dbus_and_active(self):
        engine = MonitorEngine(
            [SVC, LOG, DBUS], incident_rate=1.0, recovery_polls=5, rng=random.Random(1)
        )
        alerts = engine.tick()
        assert {a["subject"]["name"] for a in alerts} == {"telematics-agent", "can-bus"}
        assert engine.tick() == []  # already active: nothing new
        assert engine.status == LEVEL_CRITICAL

    def test_log_line_numbers_advance_per_incident(self):
        engine = MonitorEngine(
            [LOG], recovery_polls=1, incident_rate=1.0, rng=random.Random(2)
        )
        first = engine.tick()[0]["subject"]["details"]["line_matching"]["line_number"]
        engine.tick()  # OK
        second = engine.tick()[0]["subject"]["details"]["line_matching"]["line_number"]
        assert second > first


class TestMonitorOptionsValidation:
    def make(self, **options):
        config = make_standard_config()
        config.simulator.addons.monitor = AddonConfig(enabled=True, options=options)
        return config

    def test_valid_options(self):
        _validate_config(
            self.make(
                incident_rate=0.1,
                recovery_polls=2,
                incidents=[
                    {"device_id": "VIN-1", "check": "can-bus", "after_polls": 2}
                ],
            )
        )

    @pytest.mark.parametrize(
        "options",
        [
            {"incident_rate": 2},
            {"incident_rate": True},
            {"recovery_polls": 0},
            {"incidents": "x"},
            {"incidents": [{"check": "can-bus"}]},
            {"incidents": [{"device_id": "d"}]},
            {"incidents": [{"device_id": "d", "check": "c", "times": 0}]},
        ],
    )
    def test_invalid_options(self, options):
        with pytest.raises(ValueError):
            _validate_config(self.make(**options))


class TestDeviceMonitorClient:
    @pytest.mark.asyncio
    async def test_send_config_and_alerts(self):
        session = FakeSession(FakeResponse(204))
        client = DeviceMonitorClient("https://srv", session=session)
        assert await client.send_config("jwt", [SVC.as_config()]) is True
        assert session.last.url == "https://srv/api/devices/v1/devicemonitor/config"
        assert session.last.kwargs["json"] == [SVC.as_config()]
        assert await client.send_alerts("jwt", [build_alert(SVC, True)]) is True
        assert session.last.url == "https://srv/api/devices/v1/devicemonitor/alert"
        assert session.last.kwargs["headers"]["Authorization"] == "Bearer jwt"

    @pytest.mark.asyncio
    async def test_empty_list_is_noop(self):
        session = FakeSession(FakeResponse(204))
        client = DeviceMonitorClient("https://srv", session=session)
        assert await client.send_alerts("jwt", []) is True
        assert session.calls == []

    @pytest.mark.asyncio
    async def test_batches_of_128(self):
        session = FakeSession(FakeResponse(204))
        client = DeviceMonitorClient("https://srv", session=session)
        alerts = [build_alert(SVC, True) for _ in range(MAX_ITEMS + 1)]
        assert await client.send_alerts("jwt", alerts) is True
        assert [len(c.kwargs["json"]) for c in session.calls] == [MAX_ITEMS, 1]

    @pytest.mark.asyncio
    async def test_401_raises_and_500_false(self):
        client = DeviceMonitorClient(
            "https://srv", session=FakeSession(FakeResponse(401))
        )
        with pytest.raises(AuthenticationError):
            await client.send_config("jwt", [SVC.as_config()])
        client = DeviceMonitorClient(
            "https://srv", session=FakeSession(FakeResponse(500, text="x"))
        )
        assert await client.send_alerts("jwt", [build_alert(SVC, True)]) is False


class FakeMonitorClient:
    def __init__(self, ok=True):
        self.configs = []
        self.alerts = []
        self.ok = ok

    async def send_config(self, token, checks):
        self.configs.append((token, checks))
        return self.ok

    async def send_alerts(self, token, alerts):
        self.alerts.append((token, alerts))
        return self.ok

    async def close(self):
        pass


def make_monitor_simulator(**options):
    config = make_standard_config()
    config.simulator.addons.configure.enabled = False
    config.simulator.addons.monitor = AddonConfig(enabled=True, options=options)
    profile = IndustryProfile(config.industries["automotive"])
    device = Device(
        device_id="VIN-automotive-000000",
        identity_data={"mac": "AA", "vin": "VIN-1"},
        rsa_private_key="p",
        rsa_public_key="q",
        industry_profile="automotive",
        inventory_data={"device_type": "tcu-4g-lte", "artifact_name": "tcu-v1"},
    )
    device.auth_token = "jwt"
    sim = DeviceSimulator(device, profile, config, db=FakeDB())
    sim.inventory_client = FakeInventoryClient()
    sim.devicemonitor_client = FakeMonitorClient()
    return sim


class TestMonitorFlow:
    @pytest.mark.asyncio
    async def test_publishes_checks_once_per_token(self):
        sim = make_monitor_simulator()
        assert sim._monitor is not None
        await sim._monitor_tick()
        await sim._monitor_tick()
        assert len(sim.devicemonitor_client.configs) == 1
        names = [c["name"] for c in sim.devicemonitor_client.configs[0][1]]
        assert "telematics-agent" in names and "can-bus" in names
        sim.device.auth_token = "jwt2"
        await sim._monitor_tick()
        assert sim.devicemonitor_client.configs[-1][0] == "jwt2"

    @pytest.mark.asyncio
    async def test_scheduled_incident_by_identity_value(self):
        sim = make_monitor_simulator(
            recovery_polls=1,
            incidents=[{"device_id": "VIN-1", "check": "can-bus", "after_polls": 1}],
        )
        alerts = await sim._monitor_tick()
        assert [a["level"] for a in alerts] == ["CRITICAL"]
        assert sim.devicemonitor_client.alerts[-1][1] == alerts
        alerts = await sim._monitor_tick()
        assert [a["level"] for a in alerts] == ["OK"]

    @pytest.mark.asyncio
    async def test_incident_for_other_device_ignored(self):
        sim = make_monitor_simulator(
            incidents=[{"device_id": "VIN-OTHER", "check": "can-bus", "after_polls": 1}]
        )
        assert await sim._monitor_tick() == []
        assert sim.devicemonitor_client.alerts == []

    @pytest.mark.asyncio
    async def test_config_failure_retries_next_poll(self):
        sim = make_monitor_simulator()
        sim.devicemonitor_client = FakeMonitorClient(ok=False)
        await sim._monitor_tick()
        await sim._monitor_tick()
        assert len(sim.devicemonitor_client.configs) == 2

    def test_disabled_addon_has_no_engine(self):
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
        assert sim._monitor is None and sim.devicemonitor_client is None
