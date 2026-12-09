"""Tests for the LEO constellation profile (aerospace_system): spacecraft
identities, heterogeneous-fleet inventory, avionics subsystems updated radio
first and OBC last, and failure logs that name the subsystem and its bus."""

import os
import subprocess

from mender_simulator.client.deployments import Deployment
from mender_simulator.db.models import Device
from mender_simulator.simulation.profiles import IndustryProfile
from mender_simulator.simulation.system_simulator import SystemDeviceSimulator
from mender_simulator.utils.config import IndustryConfig, load_config

from tests.test_atec_fleet import make_config, uas_lidar_industry
from tests.test_orchestrator import (
    FakeDB,
    FakeDeploymentsClient,
    FakeInventoryClient,
    build_manifest_artifact,
)

REPO_ROOT = os.path.join(os.path.dirname(__file__), "..")
LEO_CONFIG = os.path.join(REPO_ROOT, "config", "config.leo-demo.yaml")
MAIN_CONFIG = os.path.join(REPO_ROOT, "config", "config.yaml")

# Radio and power first, OBC (the orchestrator host) last: what
# create-orchestrator-material.sh leo-bus-v2 emits
LEO_BUS_V2 = """\
api_version: "mender/v1"
kind: "manifest"
name: "leo-bus-v2-v2"
system_types_compatible: ["leo-bus-v2"]
component_types:
  sband-transceiver:
    artifact_name: sband-fw-v2
    update_strategy: { order: 10 }
  eps-power-unit:
    artifact_name: eps-fw-v2
    update_strategy: { order: 20 }
  adcs-controller:
    artifact_name: adcs-rtos-v2
    update_strategy: { order: 30 }
  xband-payload-sdr:
    artifact_name: sdr-fpga-v2
    update_strategy: { order: 40 }
  obc-host:
    artifact_name: buildroot-os-v2
    update_strategy: { order: 50 }
"""

ALL_SUBSYSTEMS = {
    "sband-transceiver",
    "eps-power-unit",
    "adcs-controller",
    "star-tracker",
    "propulsion-controller",
    "xband-payload-sdr",
    "obc-host",
}


def leo_industry(**overrides):
    fields = dict(
        name="leo_satellite",
        enabled=True,
        count=12,
        bandwidth_kbps=64,
        id_prefix="SAT",
        id_format="SAT-{spacecraft_id}",
        inventory={
            "device_type": "obc-linux-buildroot",
            "artifact_name": "leo-bus-v2-v1",
        },
        tier="system",
        system_type="leo-bus-v2",
        profile="aerospace_system",
        components=[
            {
                "component_type": "sband-transceiver",
                "id_format": "RF-SBAND-{site_id}",
                "initial_version": "sband-fw-v1",
                "attrs": {"bus": "uart"},
            },
            {
                "component_type": "eps-power-unit",
                "id_format": "EPS-{site_id}",
                "initial_version": "eps-fw-v1",
                "attrs": {"bus": "can"},
            },
            {
                "component_type": "adcs-controller",
                "id_format": "ADCS-{site_id}",
                "initial_version": "adcs-rtos-v1",
                "attrs": {"bus": "can"},
            },
            {
                "component_type": "xband-payload-sdr",
                "id_format": "SDR-XBAND-{site_id}",
                "initial_version": "sdr-fpga-v1",
                "attrs": {"bus": "spw"},
            },
            {
                "component_type": "obc-host",
                "id_format": "OBC-{site_id}",
                "initial_version": "buildroot-os-v1",
                "system_component": True,
            },
        ],
        extra_config={
            "hw_revisions": ["rev-b", "rev-c"],
            "orbit_planes": ["SSO-500km", "LEO-550km-INC45"],
            "gateway_nodes": ["GS-NORTH-01", "GS-SOUTH-02"],
        },
    )
    fields.update(overrides)
    return IndustryConfig(**fields)


class TestAerospaceProfile:
    def test_spacecraft_ids(self):
        profile = IndustryProfile(leo_industry())

        ids = [profile.generate_device_identity(i)["spacecraft_id"] for i in range(12)]
        assert ids[0] == "SAT-LEO-001"
        assert ids[-1] == "SAT-LEO-012"
        assert len(set(ids)) == 12
        assert "mac" in profile.generate_device_identity(0)

    def test_custom_constellation_prefix(self):
        industry = leo_industry(
            extra_config={"id_token_prefix": "SAT-POLAR", "site_number_start": 40}
        )
        identity = IndustryProfile(industry).generate_device_identity(2)
        assert identity["spacecraft_id"] == "SAT-POLAR-042"

    def test_obc_is_the_system_component_even_when_listed_last(self):
        components = IndustryProfile(leo_industry()).generate_components(3)

        assert set(components) == {
            "RF-SBAND-004",
            "EPS-004",
            "ADCS-004",
            "SDR-XBAND-004",
            "OBC-004",
        }
        assert components["OBC-004"]["system_component"] == "true"
        assert sum(1 for c in components.values() if c.get("system_component")) == 1
        assert components["ADCS-004"]["bus"] == "can"
        assert components["SDR-XBAND-004"]["bus"] == "spw"

    def test_static_inventory_segments_the_fleet(self):
        inventory = IndustryProfile(leo_industry()).generate_static_inventory(
            "SAT-leo_satellite-000000"
        )

        assert inventory["artifact_name"] == "leo-bus-v2-v1"
        assert "rootfs-image.version" not in inventory
        assert inventory["os_build"] == "buildroot-2026.02"
        assert inventory["hw_revision"] in ("rev-b", "rev-c")
        assert inventory["orbit_plane"] in ("SSO-500km", "LEO-550km-INC45")
        assert inventory["gateway_node"] in ("GS-NORTH-01", "GS-SOUTH-02")
        assert inventory["transport_layer"] == "proprietary-rf-api"
        assert inventory["comms_mode"] == "gateway-proxy"
        assert inventory["artifact_verification"] == "signed-only"
        assert inventory["mission_status"] == "mission-ready"

    def test_telemetry_and_subsystem_status(self):
        profile = IndustryProfile(leo_industry())
        inventory = profile.generate_static_inventory("x")

        passes = inventory["orbit_passes_total"]
        profile.update_telemetry(inventory)
        assert inventory["orbit_passes_total"] >= passes
        assert inventory["link_status"] in ("nominal", "degraded")
        assert inventory["last_contact_gs"] == inventory["gateway_node"]

        components = profile.generate_components(0)
        profile.update_component_telemetry(components)
        assert 70 <= components["EPS-001"]["battery_soc_pct"] <= 100
        assert components["ADCS-001"]["pointing_mode"] == "nadir"
        assert components["SDR-XBAND-001"]["calibration_status"] == "ok"
        assert components["RF-SBAND-001"]["link_quality"] == "nominal"
        assert all("serial_number" in c for c in components.values())

    def test_constrained_link_download_time(self):
        profile = IndustryProfile(leo_industry())
        # 64 KB/s: a 6.4 MB artifact takes ~100 s (±10 % jitter)
        seconds = profile.calculate_download_time(64 * 1024 * 100)
        assert 85 <= seconds <= 115

    def test_failure_reason_names_subsystem_and_bus(self):
        profile = IndustryProfile(leo_industry())
        reason = profile.component_failure_reason("ADCS-004", {"bus": "can"})
        assert reason == "ADCS-004: checksum mismatch on CAN bus"
        assert (
            IndustryProfile(uas_lidar_industry()).component_failure_reason(
                "PL-0142", {"bus": "ethernet"}
            )
            is None
        )


class TestLeoBusUpdate:
    """Radio first, OBC last; a failed ADCS commit rolls the radio and EPS
    back and the deployment log names the subsystem and the bus."""

    def make_simulator(self, fault_injection=None, index=3):
        industry = leo_industry()
        config = make_config(industry, fault_injection=fault_injection)
        profile = IndustryProfile(industry)
        device = Device(
            device_id=f"SAT-leo_satellite-{index:06d}",
            identity_data=profile.generate_device_identity(index),
            rsa_private_key="priv",
            rsa_public_key="pub",
            industry_profile="leo_satellite",
            inventory_data={"artifact_name": "leo-bus-v2-v1"},
            components_data=profile.generate_components(index),
        )
        device.auth_token = "jwt"
        simulator = SystemDeviceSimulator(device, profile, config, db=FakeDB())
        simulator.deployments_client = FakeDeploymentsClient(
            build_manifest_artifact(LEO_BUS_V2)
        )
        simulator.inventory_client = FakeInventoryClient()
        return simulator

    @staticmethod
    def deployment(name="leo-bus-v2-v2"):
        return Deployment(
            id="dep-" + name,
            artifact_name=name,
            artifact_uri="https://artifacts/x",
            artifact_size=2048,
        )

    @staticmethod
    def no_sleep(monkeypatch):
        import mender_simulator.simulation.system_simulator as mod

        async def skip(_):
            pass

        monkeypatch.setattr(mod.asyncio, "sleep", skip)
        return mod

    async def test_radio_first_obc_last(self, monkeypatch, caplog):
        mod = self.no_sleep(monkeypatch)
        simulator = self.make_simulator()

        with caplog.at_level("INFO", logger=mod.logger.name):
            await simulator._process_deployment(self.deployment())

        assert simulator.deployments_client.statuses[-1] == "success"
        components = simulator.device.components_data
        assert components["OBC-004"]["version"] == "buildroot-os-v2"
        assert components["RF-SBAND-004"]["version"] == "sband-fw-v2"
        # Current software (UI) follows the OBC rootfs, not the manifest
        assert (
            simulator._inventory_extras()["rootfs-image.version"] == "buildroot-os-v2"
        )
        updates = [m for m in caplog.messages if "updating component" in m]
        assert [m.split("updating component ")[1].split(" ")[0] for m in updates] == [
            "RF-SBAND-004",
            "EPS-004",
            "ADCS-004",
            "SDR-XBAND-004",
            "OBC-004",
        ]

    async def test_adcs_failure_rolls_back_radio_and_eps(self, monkeypatch):
        self.no_sleep(monkeypatch)
        simulator = self.make_simulator(
            [
                {
                    "device_id": "SAT-LEO-004",
                    "component_type": "adcs-controller",
                    "artifact_name": "leo-bus-v2-v2",
                    "times": 1,
                }
            ]
        )

        await simulator._process_deployment(self.deployment())

        components = simulator.device.components_data
        assert simulator.deployments_client.statuses[-1] == "failure"
        for comp_id in ("RF-SBAND-004", "EPS-004", "ADCS-004", "OBC-004"):
            assert components[comp_id]["version"].endswith("-v1"), comp_id
        assert simulator.device.inventory_data["artifact_name"] == "leo-bus-v2-v1"
        assert simulator.mission_status == "mission-ready"

        messages = [log["message"] for log in simulator.deployments_client.logs]
        assert (
            "##### [adcs-controller-interface] ADCS-004: checksum mismatch on CAN bus"
            in messages
        )
        assert any("ADCS-004 (adcs-controller) did not commit" in m for m in messages)
        rollbacks = [m for m in messages if m.startswith("Rollback: component")]
        assert [m.split()[2] for m in rollbacks] == ["EPS-004", "RF-SBAND-004"]

        # the fault budget is spent: the redeploy brings the OBC to v2 last
        await simulator._process_deployment(self.deployment())
        assert simulator.deployments_client.statuses[-1] == "success"
        assert components["OBC-004"]["version"] == "buildroot-os-v2"


class TestLeoConfigs:
    def test_main_config_has_the_profile_disabled(self):
        config = load_config(MAIN_CONFIG)
        industry = config.industries["leo_satellite"]

        assert not industry.enabled
        assert industry.profile_key == "aerospace_system"
        assert industry.tier == "system"
        assert industry.system_type == "leo-bus-v2"
        assert industry.bandwidth_kbps == 64
        assert {c["component_type"] for c in industry.components} == ALL_SUBSYSTEMS

    def test_demo_config_loads(self):
        config = load_config(LEO_CONFIG)
        industry = config.industries["leo_satellite"]

        assert industry.enabled and industry.count == 12
        profile = IndustryProfile(industry)
        ids = {
            profile.generate_device_identity(i)["spacecraft_id"]
            for i in range(industry.count)
        }
        fault = config.simulator.fault_injection[0]
        assert fault["device_id"] in ids
        assert fault["component_type"] == "adcs-controller"
        assert fault["artifact_name"] == "leo-bus-v2-v2"

        components = profile.generate_components(0)
        assert len(components) == 7
        assert components["OBC-001"]["system_component"] == "true"
        assert {c["component_type"] for c in components.values()} == ALL_SUBSYSTEMS


class TestMaterialScript:
    def test_usage_lists_leo_profile(self):
        script = os.path.join(REPO_ROOT, "scripts", "create-orchestrator-material.sh")
        result = subprocess.run([script], capture_output=True, text=True)

        assert result.returncode == 1
        assert "leo-bus-v2" in result.stdout
