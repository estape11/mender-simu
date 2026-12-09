"""Tests for the Drone Dominance demo fleet: mission-area tail numbers on
the shared uas_system profile, the committed config, and a vendor fix that
only touches two of nine component types (see docs/demo-drone-dominance.md)."""

import os
import subprocess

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
DD_CONFIG = os.path.join(REPO_ROOT, "config", "config.dd-demo.yaml")

# The fix: gnss-ins and c2-link move to v2.4, the other seven stay at v2.3
# (what create-orchestrator-material.sh emits with FIX_SCOPE="gnss-ins c2-link")
ALPHA_DS_V24 = """\
api_version: "mender/v1"
kind: "manifest"
name: "alpha-ds-v2.4"
system_types_compatible: ["dd-deep-strike"]
component_types:
  autonomy-compute:
    artifact_name: ac-os-v2.3
    update_strategy: { order: 10 }
  flight-controller:
    artifact_name: fc-fw-v2.3
    update_strategy: { order: 20 }
  esc:
    artifact_name: esc-fw-v2.3
    update_strategy: { order: 25 }
  gnss-ins:
    artifact_name: nav-fw-v2.4
    update_strategy: { order: 30 }
  c2-link:
    artifact_name: link-fw-v2.4
    update_strategy: { order: 40 }
  battery-mgmt:
    artifact_name: bms-fw-v2.3
    update_strategy: { order: 60 }
"""


def deep_strike_industry(**overrides):
    fields = dict(
        name="dd_deep_strike",
        enabled=True,
        count=6,
        bandwidth_kbps=400,
        id_prefix="DD",
        id_format="DD-{tail_number}",
        inventory={
            "device_type": "fpv-10in-ds",
            "artifact_name": "alpha-ds-v2.3",
            "vendor": "alpha",
            "lot": "07",
            "mission_area": "A",
        },
        tier="system",
        system_type="dd-deep-strike",
        profile="uas_system",
        components=[
            {
                "component_type": "autonomy-compute",
                "id_format": "AC-{tail}",
                "initial_version": "ac-os-v2.3",
                "system_component": True,
            },
            {
                "component_type": "flight-controller",
                "id_format": "FC-{tail}",
                "initial_version": "fc-fw-v2.3",
            },
            {
                "component_type": "esc",
                "id_format": "ESC-{tail}-{n}",
                "count": 4,
                "initial_version": "esc-fw-v2.3",
            },
            {
                "component_type": "gnss-ins",
                "id_format": "NAV-{tail}",
                "initial_version": "nav-fw-v2.3",
            },
            {
                "component_type": "c2-link",
                "id_format": "RL-{tail}",
                "initial_version": "link-fw-v2.3",
            },
            {
                "component_type": "battery-mgmt",
                "id_format": "BMS-{tail}",
                "initial_version": "bms-fw-v2.3",
            },
        ],
        extra_config={
            "id_token_prefix": "A",
            "site_number_start": 417,
            "site_token_width": 4,
            "payload_class": "deep-strike",
            "airframe": "fpv-10in",
        },
    )
    fields.update(overrides)
    return IndustryConfig(**fields)


class TestDeepStrikeProfile:
    def test_tail_number_uses_mission_area_prefix(self):
        profile = IndustryProfile(deep_strike_industry())

        identity = profile.generate_device_identity(0)
        assert identity["tail_number"] == "A-0417"

        tails = [profile.generate_device_identity(i)["tail_number"] for i in range(6)]
        assert tails == ["A-0417", "A-0418", "A-0419", "A-0420", "A-0421", "A-0422"]

    def test_default_prefix_still_uas(self):
        industry = deep_strike_industry(
            extra_config={"site_number_start": 140, "site_token_width": 4}
        )
        identity = IndustryProfile(industry).generate_device_identity(2)
        assert identity["tail_number"] == "UAS-0142"

    def test_component_ids_share_tail(self):
        components = IndustryProfile(deep_strike_industry()).generate_components(4)

        assert set(components) == {
            "AC-0421",
            "FC-0421",
            "ESC-0421-1",
            "ESC-0421-2",
            "ESC-0421-3",
            "ESC-0421-4",
            "NAV-0421",
            "RL-0421",
            "BMS-0421",
        }
        assert components["AC-0421"]["system_component"] == "true"
        assert components["RL-0421"]["version"] == "link-fw-v2.3"

    def test_static_inventory_carries_lot_attributes(self):
        inventory = IndustryProfile(deep_strike_industry()).generate_static_inventory(
            "DD-dd_deep_strike-000000"
        )

        assert inventory["artifact_name"] == "alpha-ds-v2.3"
        assert "rootfs-image.version" not in inventory
        assert inventory["vendor"] == "alpha"
        assert inventory["lot"] == "07"
        assert inventory["mission_area"] == "A"
        assert inventory["payload_class"] == "deep-strike"
        assert inventory["airframe"] == "fpv-10in"
        assert inventory["mission_status"] == "mission-ready"


class TestVendorFixOnlyTouchesChangedComponents:
    """alpha-ds-v2.4 mixes versions: the Orchestrator skips components already
    at target and only installs gnss-ins and c2-link."""

    def make_simulator(self, fault_injection=None, index=4):
        industry = deep_strike_industry()
        config = make_config(industry, fault_injection=fault_injection)
        profile = IndustryProfile(industry)
        device = Device(
            device_id=f"DD-dd_deep_strike-{index:06d}",
            identity_data=profile.generate_device_identity(index),
            rsa_private_key="priv",
            rsa_public_key="pub",
            industry_profile="dd_deep_strike",
            inventory_data={"artifact_name": "alpha-ds-v2.3"},
            components_data=profile.generate_components(index),
        )
        device.auth_token = "jwt"
        simulator = SystemDeviceSimulator(device, profile, config, db=FakeDB())
        simulator.deployments_client = FakeDeploymentsClient(
            build_manifest_artifact(ALPHA_DS_V24)
        )
        simulator.inventory_client = FakeInventoryClient()
        return simulator

    @staticmethod
    def deployment(name="alpha-ds-v2.4"):
        return Deployment(
            id="dep-" + name,
            artifact_name=name,
            artifact_uri="https://artifacts/x",
            artifact_size=2048,
        )

    async def test_mixed_version_manifest_installs_two_components(
        self, monkeypatch, caplog
    ):
        import mender_simulator.simulation.system_simulator as mod

        async def no_sleep(_):
            pass

        monkeypatch.setattr(mod.asyncio, "sleep", no_sleep)
        simulator = self.make_simulator()

        with caplog.at_level("INFO", logger=mod.logger.name):
            await simulator._process_deployment(self.deployment())

        components = simulator.device.components_data
        assert simulator.deployments_client.statuses[-1] == "success"
        assert components["NAV-0421"]["version"] == "nav-fw-v2.4"
        assert components["RL-0421"]["version"] == "link-fw-v2.4"
        for comp_id in ("AC-0421", "FC-0421", "ESC-0421-1", "BMS-0421"):
            assert components[comp_id]["version"].endswith("-v2.3"), comp_id
        assert simulator.device.inventory_data["artifact_name"] == "alpha-ds-v2.4"
        # Current software (UI) = rootfs of the airframe computer, untouched
        # by the v2.4 fix; the manifest is what moved to v2.4
        assert simulator._inventory_extras()["rootfs-image.version"] == "ac-os-v2.3"

        # the seven components already at target (AC, FC, ESC x4, BMS) are
        # skipped; the deployment log is only uploaded on failure, so the
        # skip lines live in the simulator log
        assert simulator.deployments_client.logs is None
        skipped = [m for m in caplog.messages if "already at" in m and "skipping" in m]
        assert len(skipped) == 7
        assert not any("NAV-0421" in m or "RL-0421" in m for m in skipped)
        assert sum("updating component" in m for m in caplog.messages) == 2

    async def test_fault_on_c2_link_rolls_back_the_nav(self, monkeypatch):
        import mender_simulator.simulation.system_simulator as mod

        async def no_sleep(_):
            pass

        monkeypatch.setattr(mod.asyncio, "sleep", no_sleep)
        simulator = self.make_simulator(
            [
                {
                    "device_id": "A-0421",
                    "component_type": "c2-link",
                    "artifact_name": "alpha-ds-v2.4",
                    "times": 1,
                }
            ]
        )

        await simulator._process_deployment(self.deployment())

        components = simulator.device.components_data
        assert simulator.deployments_client.statuses[-1] == "failure"
        assert components["NAV-0421"]["version"] == "nav-fw-v2.3"
        assert components["RL-0421"]["version"] == "link-fw-v2.3"
        assert simulator.device.inventory_data["artifact_name"] == "alpha-ds-v2.3"
        assert simulator.mission_status == "mission-ready"
        messages = [log["message"] for log in simulator.deployments_client.logs]
        assert any("Rollback: component NAV-0421" in m for m in messages)

        # redeploy: budget spent, the lot converges
        await simulator._process_deployment(self.deployment())
        assert simulator.deployments_client.statuses[-1] == "success"
        assert components["RL-0421"]["version"] == "link-fw-v2.4"


class TestDroneDominanceConfig:
    """The committed demo config must load and describe the planned lots."""

    def test_config_loads(self):
        config = load_config(DD_CONFIG)

        systems = {
            name: ind
            for name, ind in config.industries.items()
            if ind.enabled and ind.tier == "system"
        }
        assert set(systems) == {"dd_deep_strike", "dd_cqb"}
        assert sum(i.count for i in systems.values()) == 12
        assert {i.profile_key for i in systems.values()} == {"uas_system"}
        assert {i.system_type for i in systems.values()} == {
            "dd-deep-strike",
            "dd-cqb",
        }
        fault = config.simulator.fault_injection[0]
        assert fault["device_id"] == "A-0421"
        assert fault["component_type"] == "c2-link"
        assert fault["artifact_name"] == "alpha-ds-v2.4"

    def test_tail_numbers_and_components(self):
        config = load_config(DD_CONFIG)
        expected = {"dd_deep_strike": "A-0417", "dd_cqb": "B-0088"}
        for name, first_tail in expected.items():
            industry = config.industries[name]
            profile = IndustryProfile(industry)
            assert profile.generate_device_identity(0)["tail_number"] == first_tail
            components = profile.generate_components(0)
            specs_total = sum(c.get("count", 1) for c in industry.components)
            assert len(components) == specs_total == 12, name
            assert (
                sum(1 for c in components.values() if c.get("system_component")) == 1
            ), name
            assert {c["component_type"] for c in components.values()} == {
                "autonomy-compute",
                "flight-controller",
                "esc",
                "gnss-ins",
                "c2-link",
                "video-link",
                "target-recognition",
                "battery-mgmt",
                "payload-interface",
            }

    def test_fault_device_exists_in_fleet(self):
        config = load_config(DD_CONFIG)
        industry = config.industries["dd_deep_strike"]
        profile = IndustryProfile(industry)
        tails = {
            profile.generate_device_identity(i)["tail_number"]
            for i in range(industry.count)
        }
        assert config.simulator.fault_injection[0]["device_id"] in tails


class TestMaterialScript:
    def test_usage_lists_dd_profiles_and_fix_scope(self):
        script = os.path.join(REPO_ROOT, "scripts", "create-orchestrator-material.sh")
        result = subprocess.run([script], capture_output=True, text=True)

        assert result.returncode == 1
        for token in ("alpha-ds", "alpha-cqb", "dd", "FIX_SCOPE"):
            assert token in result.stdout, token
