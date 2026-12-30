"""Tests for the NAVAIR demo: fielded aircraft as Systems (naval_aircraft:
Bureau Number identities, squadron / station / block segmentation, LRUs
updated datalink first and mission computer last, BIT failure logs that name
the LRU and its bus) and lab / integration bench nodes as standard devices
(navair_lab: rootfs per site and program)."""

import os

from mender_simulator.client.deployments import Deployment
from mender_simulator.db.models import Device
from mender_simulator.simulation.profiles import IndustryProfile
from mender_simulator.simulation.system_simulator import SystemDeviceSimulator
from mender_simulator.utils.config import IndustryConfig, load_config

from tests.test_atec_fleet import make_config
from tests.test_orchestrator import (
    FakeDB,
    FakeDeploymentsClient,
    FakeInventoryClient,
    build_manifest_artifact,
)

REPO_ROOT = os.path.join(os.path.dirname(__file__), "..")
NAVAIR_CONFIG = os.path.join(REPO_ROOT, "config", "config.navair-demo.yaml")
MAIN_CONFIG = os.path.join(REPO_ROOT, "config", "config.yaml")
MATERIAL = os.path.join(REPO_ROOT, "scripts", "create-orchestrator-material.sh")

# What create-orchestrator-material.sh cmv22 emits for v26.2: datalink first,
# mission computer (the orchestrator host) last
CMV22_V26_2 = """\
api_version: "mender/v1"
kind: "manifest"
name: "cmv22-v26.2"
system_types_compatible: ["cmv-22b"]
component_types:
  datalink-terminal:
    artifact_name: dlt-fw-v26.2
    update_strategy: { order: 10 }
  comm-nav-radio:
    artifact_name: cnr-fw-v26.2
    update_strategy: { order: 20 }
  flight-control-computer:
    artifact_name: fcc-sw-v26.2
    update_strategy: { order: 30 }
  cockpit-display-unit:
    artifact_name: cdu-fw-v26.2
    update_strategy: { order: 40 }
  health-monitoring-unit:
    artifact_name: hums-fw-v26.2
    update_strategy: { order: 50 }
  mission-computer:
    artifact_name: mc-os-v26.2
    update_strategy: { order: 60 }
"""

CMV22_LRUS = {
    "datalink-terminal",
    "comm-nav-radio",
    "flight-control-computer",
    "cockpit-display-unit",
    "health-monitoring-unit",
    "mission-computer",
}


def cmv22_industry(**overrides):
    fields = dict(
        name="cmv22",
        enabled=True,
        count=8,
        bandwidth_kbps=2000,
        id_prefix="ACFT",
        id_format="ACFT-{buno}",
        inventory={
            "device_type": "cmv-22b-mission-computer",
            "artifact_name": "cmv22-v26.1",
        },
        tier="system",
        system_type="cmv-22b",
        profile="naval_aircraft",
        components=[
            {
                "component_type": "datalink-terminal",
                "id_format": "DLT-{site_id}",
                "initial_version": "dlt-fw-v26.1",
                "attrs": {"bus": "ethernet"},
            },
            {
                "component_type": "comm-nav-radio",
                "id_format": "CNR-{site_id}",
                "initial_version": "cnr-fw-v26.1",
                "attrs": {"bus": "arinc-429"},
            },
            {
                "component_type": "flight-control-computer",
                "id_format": "FCC-{site_id}",
                "initial_version": "fcc-sw-v26.1",
                "attrs": {"bus": "1553"},
            },
            {
                "component_type": "cockpit-display-unit",
                "id_format": "CDU-{site_id}",
                "initial_version": "cdu-fw-v26.1",
                "attrs": {"bus": "1553"},
            },
            {
                "component_type": "mission-computer",
                "id_format": "MC-{site_id}",
                "initial_version": "mc-os-v26.1",
                "system_component": True,
            },
        ],
        extra_config={
            "buno_prefix": "169",
            "site_number_start": 801,
            "platform": "CMV-22B",
            "squadrons": ["VRM-30", "VRM-40"],
            "home_stations": ["NAS North Island", "NAS Norfolk"],
            "avionics_blocks": ["blk-10", "blk-20"],
        },
    )
    fields.update(overrides)
    return IndustryConfig(**fields)


def lab_industry(**overrides):
    fields = dict(
        name="navair_lab",
        enabled=True,
        count=40,
        bandwidth_kbps=100000,
        id_prefix="LAB",
        id_format="LAB-{asset_tag}",
        inventory={"device_type": "sil-node-x86", "artifact_name": "v1.0.0"},
        extra_config={
            "asset_tag_prefix": "NAWCAD",
            "sites": ["NAS Patuxent River", "NAWCWD China Lake"],
            "labs": ["SIL-A", "HIL-1"],
            "programs": ["CMV-22B", "MH-60R", "MQ-25A"],
        },
    )
    fields.update(overrides)
    return IndustryConfig(**fields)


class TestNavalAircraftProfile:
    def test_bureau_numbers_from_prefix_and_site_token(self):
        profile = IndustryProfile(cmv22_industry())

        bunos = [profile.generate_device_identity(i)["buno"] for i in range(8)]
        assert bunos[0] == "169801"
        assert bunos[-1] == "169808"
        assert len(set(bunos)) == 8
        assert "mac" in profile.generate_device_identity(0)

    def test_platforms_do_not_collide(self):
        mh60r = cmv22_industry(
            name="mh60r",
            system_type="mh-60r",
            extra_config={"buno_prefix": "168", "site_number_start": 601},
        )
        assert IndustryProfile(mh60r).generate_device_identity(0)["buno"] == "168601"

    def test_mission_computer_is_the_system_component_listed_last(self):
        components = IndustryProfile(cmv22_industry()).generate_components(3)

        assert set(components) == {"DLT-804", "CNR-804", "FCC-804", "CDU-804", "MC-804"}
        assert components["MC-804"]["system_component"] == "true"
        assert sum(1 for c in components.values() if c.get("system_component")) == 1
        assert components["CDU-804"]["bus"] == "1553"
        assert components["CNR-804"]["bus"] == "arinc-429"
        assert components["DLT-804"]["bus"] == "ethernet"

    def test_static_inventory_segments_the_fleet(self):
        inventory = IndustryProfile(cmv22_industry()).generate_static_inventory(
            "ACFT-cmv22-000000"
        )

        assert inventory["artifact_name"] == "cmv22-v26.1"  # installed manifest
        assert "rootfs-image.version" not in inventory
        assert inventory["platform"] == "CMV-22B"
        assert inventory["squadron"] in ("VRM-30", "VRM-40")
        assert inventory["home_station"] in ("NAS North Island", "NAS Norfolk")
        assert inventory["avionics_block"] in ("blk-10", "blk-20")
        assert inventory["maintenance_level"] == "O-level"
        assert inventory["artifact_verification"] == "signed-only"
        assert inventory["identity_key_storage"] == "tpm"
        assert inventory["network_environment"] in ("flight-line", "hangar", "embarked")
        assert inventory["mission_status"] == "mission-ready"

    def test_telemetry_and_lru_status(self):
        profile = IndustryProfile(cmv22_industry())
        inventory = profile.generate_static_inventory("x")

        hours = inventory["flight_hours"]
        profile.update_telemetry(inventory)
        assert inventory["flight_hours"] >= hours
        assert inventory["link_status"] in ("nominal", "degraded")

        components = profile.generate_components(0)
        profile.update_component_telemetry(components)
        assert all(c["bit_status"] == "pass" for c in components.values())
        assert components["DLT-801"]["link_quality"] == "nominal"
        assert "link_quality" not in components["CDU-801"]
        assert all("serial_number" in c for c in components.values())

    def test_failure_reason_names_lru_and_bus(self):
        profile = IndustryProfile(cmv22_industry())
        assert (
            profile.component_failure_reason("CDU-804", {"bus": "1553"})
            == "CDU-804: post-load BIT failed on MIL-STD-1553 bus"
        )
        assert (
            profile.component_failure_reason("CNR-804", {"bus": "arinc-429"})
            == "CNR-804: post-load BIT failed on ARINC-429 bus"
        )
        assert (
            profile.component_failure_reason("DLT-804", {"bus": "ethernet"})
            == "DLT-804: post-load BIT failed on Ethernet bus"
        )


class TestLabProfile:
    def test_asset_tags(self):
        profile = IndustryProfile(lab_industry())
        tags = [profile.generate_device_identity(i)["asset_tag"] for i in range(40)]
        assert tags[0] == "NAWCAD-00001"
        assert tags[-1] == "NAWCAD-00040"
        assert len(set(tags)) == 40

    def test_rootfs_artifact_and_bench_attributes(self):
        profile = IndustryProfile(lab_industry())
        inventory = profile.generate_static_inventory("LAB-navair_lab-000000")

        # standard tier: {device_type}-{version}, same as create-demo-artifacts.sh
        assert inventory["artifact_name"] == "sil-node-x86-v1.0.0"
        assert inventory["rootfs-image.version"] == "sil-node-x86-v1.0.0"
        assert inventory["site"] in ("NAS Patuxent River", "NAWCWD China Lake")
        assert inventory["lab"] in ("SIL-A", "HIL-1")
        assert inventory["program"] in ("CMV-22B", "MH-60R", "MQ-25A")
        assert inventory["bench_role"] in (
            "sil-node",
            "hil-rig",
            "data-logger",
            "test-controller",
        )
        assert inventory["os_build"] == "navair-linux-2026.11"
        assert inventory["config_baseline"] == "lab-baseline-26.1"
        assert inventory["bench_status"] == "available"

    def test_bench_status_changes_rarely(self, monkeypatch):
        profile = IndustryProfile(lab_industry())
        inventory = profile.generate_static_inventory("x")
        monkeypatch.setattr(
            "mender_simulator.simulation.profiles.random.random", lambda: 0.5
        )
        profile.update_telemetry(inventory)
        assert inventory["bench_status"] == "available"
        assert "last_seen" in inventory


class TestCmv22Update:
    """Datalink first, mission computer last; a failed CDU commit rolls the
    datalink, radio and FCC back and the log names the LRU and the bus."""

    def make_simulator(self, fault_injection=None, index=3):
        industry = cmv22_industry()
        config = make_config(industry, fault_injection=fault_injection)
        profile = IndustryProfile(industry)
        device = Device(
            device_id=f"ACFT-cmv22-{index:06d}",
            identity_data=profile.generate_device_identity(index),
            rsa_private_key="priv",
            rsa_public_key="pub",
            industry_profile="cmv22",
            inventory_data={"artifact_name": "cmv22-v26.1"},
            components_data=profile.generate_components(index),
        )
        device.auth_token = "jwt"
        simulator = SystemDeviceSimulator(device, profile, config, db=FakeDB())
        simulator.deployments_client = FakeDeploymentsClient(
            build_manifest_artifact(CMV22_V26_2)
        )
        simulator.inventory_client = FakeInventoryClient()
        return simulator

    @staticmethod
    def deployment(name="cmv22-v26.2"):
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

    async def test_datalink_first_mission_computer_last(self, monkeypatch, caplog):
        mod = self.no_sleep(monkeypatch)
        simulator = self.make_simulator()

        with caplog.at_level("INFO", logger=mod.logger.name):
            await simulator._process_deployment(self.deployment())

        assert simulator.deployments_client.statuses[-1] == "success"
        components = simulator.device.components_data
        assert components["MC-804"]["version"] == "mc-os-v26.2"
        assert components["DLT-804"]["version"] == "dlt-fw-v26.2"
        assert simulator._inventory_extras()["rootfs-image.version"] == "mc-os-v26.2"
        updates = [m for m in caplog.messages if "updating component" in m]
        assert [m.split("updating component ")[1].split(" ")[0] for m in updates] == [
            "DLT-804",
            "CNR-804",
            "FCC-804",
            "CDU-804",
            "MC-804",
        ]

    async def test_cdu_failure_rolls_back_datalink_radio_and_fcc(self, monkeypatch):
        self.no_sleep(monkeypatch)
        simulator = self.make_simulator(
            [
                {
                    "device_id": "169804",  # the BuNo, as in the demo config
                    "component_type": "cockpit-display-unit",
                    "artifact_name": "cmv22-v26.2",
                    "times": 1,
                }
            ]
        )

        await simulator._process_deployment(self.deployment())

        components = simulator.device.components_data
        assert simulator.deployments_client.statuses[-1] == "failure"
        for comp_id in ("DLT-804", "CNR-804", "FCC-804", "CDU-804", "MC-804"):
            assert components[comp_id]["version"].endswith("-v26.1"), comp_id
        assert simulator.device.inventory_data["artifact_name"] == "cmv22-v26.1"
        assert simulator.mission_status == "mission-ready"

        messages = [log["message"] for log in simulator.deployments_client.logs]
        assert (
            "##### [cockpit-display-unit-interface] CDU-804: post-load BIT failed "
            "on MIL-STD-1553 bus" in messages
        )
        rollbacks = [m for m in messages if m.startswith("Rollback: component")]
        assert [m.split()[2] for m in rollbacks] == ["FCC-804", "CNR-804", "DLT-804"]

        # fault budget spent: the redeploy succeeds, mission computer last
        await simulator._process_deployment(self.deployment())
        assert simulator.deployments_client.statuses[-1] == "success"
        assert components["MC-804"]["version"] == "mc-os-v26.2"


class TestNavairConfigs:
    def test_main_config_has_the_industries_disabled(self):
        config = load_config(MAIN_CONFIG)
        for name in ("cmv22", "mh60r", "mq25", "navair_lab"):
            assert not config.industries[name].enabled, name
        assert config.industries["cmv22"].profile_key == "naval_aircraft"
        assert config.industries["navair_lab"].profile_key == "navair_lab"

    def test_demo_config_loads(self):
        config = load_config(NAVAIR_CONFIG)
        aircraft = {
            k: v
            for k, v in config.industries.items()
            if v.enabled and v.tier == "system"
        }
        assert {k: v.count for k, v in aircraft.items()} == {
            "cmv22": 8,
            "mh60r": 10,
            "mq25": 6,
        }
        assert all(v.profile_key == "naval_aircraft" for v in aircraft.values())
        assert {v.system_type for v in aircraft.values()} == {
            "cmv-22b",
            "mh-60r",
            "mq-25a",
        }
        assert {c["component_type"] for c in config.industries["cmv22"].components} == (
            CMV22_LRUS
        )
        # exactly one system component per platform, listed last
        for v in aircraft.values():
            marked = [c for c in v.components if c.get("system_component")]
            assert len(marked) == 1 and v.components[-1] is marked[0]
        # the datalink terminal is common to the three platforms
        for v in aircraft.values():
            assert v.components[0]["component_type"] == "datalink-terminal"
            assert v.components[0]["initial_version"] == "dlt-fw-v26.1"
        lab = config.industries["navair_lab"]
        assert lab.enabled and lab.tier == "standard" and lab.count == 40
        assert lab.inventory["device_type"] == "sil-node-x86"
        assert config.simulator.fault_injection[0]["device_id"] == "169804"
        assert config.simulator.fault_injection[0]["artifact_name"] == "cmv22-v26.2"

    def test_material_script_orders_match_the_config(self):
        from mender_simulator.animate import parse_material_orders

        orders = parse_material_orders(open(MATERIAL).read())
        for system_type, host in (
            ("cmv-22b", "mission-computer"),
            ("mh-60r", "mission-processor"),
            ("mq-25a", "vehicle-management-computer"),
        ):
            assert orders[system_type]["datalink-terminal"] == 10
            assert orders[system_type][host] == max(orders[system_type].values())
        assert orders["cmv-22b"]["cockpit-display-unit"] == 40
        config = load_config(NAVAIR_CONFIG)
        for name, system_type in (
            ("cmv22", "cmv-22b"),
            ("mh60r", "mh-60r"),
            ("mq25", "mq-25a"),
        ):
            assert {
                c["component_type"] for c in config.industries[name].components
            } == set(orders[system_type])
