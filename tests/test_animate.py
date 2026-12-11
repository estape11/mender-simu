"""Tests for the animation generator (mender_simulator.animate).

The scene is pure data built from a real simulator config + a scenario
YAML; the HTML just embeds it next to the shared engine and story. The
rendered animations are checked visually with scripts/animation-check.js
(Playwright); here we check what the story receives.
"""

import json
from pathlib import Path

import pytest
import yaml

from mender_simulator.animate import (
    build_scene,
    load_scenario,
    parse_material_orders,
    render_html,
)
from mender_simulator.animate.cli import main as animate_main
from mender_simulator.utils.config import load_config

ROOT = Path(__file__).resolve().parent.parent
MATERIAL = (ROOT / "scripts" / "create-orchestrator-material.sh").read_text()
LEO_CONFIG = str(ROOT / "config" / "config.leo-demo.yaml")
LEO_SCENARIO = str(ROOT / "docs" / "animations" / "leo-constellation.yaml")
DD_CONFIG = str(ROOT / "config" / "config.dd-demo.yaml")
DD_SCENARIO = str(ROOT / "docs" / "animations" / "drone-dominance.yaml")
NAVAIR_CONFIG = str(ROOT / "config" / "config.navair-demo.yaml")
NAVAIR_SCENARIO = str(ROOT / "docs" / "animations" / "navair-cmv22.yaml")
NAVAIR_SCENARIOS = {
    "navair-cmv22.html": NAVAIR_SCENARIO,
    "navair-mh60r.html": str(ROOT / "docs" / "animations" / "navair-mh60r.yaml"),
    "navair-mq25.html": str(ROOT / "docs" / "animations" / "navair-mq25.yaml"),
}


@pytest.fixture(scope="module")
def leo_scene():
    return build_scene(load_config(LEO_CONFIG), load_scenario(LEO_SCENARIO), MATERIAL)


@pytest.fixture(scope="module")
def dd_scene():
    return build_scene(load_config(DD_CONFIG), load_scenario(DD_SCENARIO), MATERIAL)


class TestMaterialOrders:
    def test_orders_follow_the_material_script(self):
        orders = parse_material_orders(MATERIAL)
        assert orders["leo-bus-v2"]["obc-host"] == 50
        assert orders["leo-bus-v2"]["sband-transceiver"] == 10
        # one COMPONENTS line serves both Drone Dominance system types
        assert orders["dd-deep-strike"]["c2-link"] == 40
        assert orders["dd-cqb"]["gnss-ins"] == 30
        # computed SYSTEM_TYPE="$PROFILE" blocks are skipped
        assert "uas-lidar" not in orders

    def test_fallback_to_config_order_without_script(self):
        scene = build_scene(load_config(LEO_CONFIG), load_scenario(LEO_SCENARIO))
        assert [c["order"] for c in scene["components"]] == [10, 20, 30, 40, 50, 60, 70]


class TestLeoScene:
    def test_fleet_ids_match_the_profile(self, leo_scene):
        ids = [d["id"] for d in leo_scene["devices"]]
        assert ids[:3] == ["SAT-LEO-001", "SAT-LEO-002", "SAT-LEO-003"]
        assert len(ids) == 12
        dev4 = next(d for d in leo_scene["devices"] if d["id"] == "SAT-LEO-004")
        assert dev4["components"]["adcs-controller"] == "ADCS-004"
        assert dev4["components"]["obc-host"] == "OBC-004"

    def test_components_in_material_order_obc_last(self, leo_scene):
        types = [c["type"] for c in leo_scene["components"]]
        assert types[0] == "sband-transceiver"
        assert types[-1] == "obc-host"
        assert leo_scene["components"][-1]["system_component"] is True
        assert leo_scene["release"]["changed"] == types  # changed: all
        assert leo_scene["components"][2]["to"] == "adcs-rtos-v2"
        assert leo_scene["components"][2]["bus"] == "can"

    def test_fault_from_config_with_the_simulator_log(self, leo_scene):
        f = leo_scene["fault"]
        assert f["device"] == "SAT-LEO-004"
        assert f["component_id"] == "ADCS-004"
        assert f["reason"] == "ADCS-004: checksum mismatch on CAN bus"
        messages = [m for _, m in f["log"]]
        assert (
            "##### [adcs-controller-interface] ADCS-004: checksum mismatch on CAN bus"
            in messages
        )
        assert messages[-1] == (
            "Rollback: component RF-SBAND-004 (sband-transceiver) "
            "restored to sband-fw-v1"
        )
        assert f["rollback"] == ["eps-power-unit", "sband-transceiver"]

    def test_story_devices_are_forced_into_the_group(self, leo_scene):
        by_id = {d["id"]: d for d in leo_scene["devices"]}
        assert leo_scene["group"]["value"] == "rev-b"
        assert by_id["SAT-LEO-001"]["in_scope"]  # canary
        assert by_id["SAT-LEO-004"]["in_scope"]  # fault device
        assert by_id["SAT-LEO-004"]["attrs"]["hw_revision"] == "rev-b"
        assert not by_id["SAT-LEO-002"]["in_scope"]  # alternates over the values
        assert leo_scene["group"]["size"] == sum(d["in_scope"] for d in by_id.values())
        assert set(by_id["SAT-LEO-002"]["attrs"]) == {"hw_revision", "orbit_plane"}

    def test_chapters_cover_the_timeline(self, leo_scene):
        ch = {c["key"]: c for c in leo_scene["chapters"]}
        tl = leo_scene["timeline"]
        assert ch["all"]["b"] == leo_scene["duration"]
        assert ch["c3"]["a"] < tl["canary_start"] < tl["canary_end"] < ch["c4"]["a"]
        # 7 components change: 7 * (2.2 + 0.4) seconds of canary update
        assert tl["canary_end"] - tl["canary_start"] == pytest.approx(7 * 2.6)
        # the redeploy of the faulty device ends before the record chapter
        assert tl["redeploy_at"] + tl["device_dur"] < ch["c5"]["a"]
        assert ch["c4"]["b"] == ch["c5"]["a"]


class TestDroneDominanceScene:
    def test_partial_release_only_changes_the_fix_scope(self, dd_scene):
        assert dd_scene["release"]["manifest_from"] == "alpha-ds-v2.3"
        assert dd_scene["release"]["manifest_to"] == "alpha-ds-v2.4"
        assert dd_scene["release"]["changed"] == ["gnss-ins", "c2-link"]
        by_type = {c["type"]: c for c in dd_scene["components"]}
        assert by_type["gnss-ins"]["to"] == "nav-fw-v2.4"
        assert by_type["autonomy-compute"]["to"] == "ac-os-v2.3"
        assert by_type["autonomy-compute"]["system_component"]
        assert by_type["autonomy-compute"]["order"] == 10  # the host updates first

    def test_constant_group_attribute_puts_everyone_in_scope(self, dd_scene):
        assert all(d["in_scope"] for d in dd_scene["devices"])
        assert dd_scene["group"]["size"] == 6
        assert dd_scene["fault"]["component_id"] == "RL-0421"
        assert dd_scene["fault"]["reason"] is None  # uas_system keeps the generic log
        assert dd_scene["fault"]["rollback"] == ["gnss-ins"]


class TestNavairScene:
    def test_squadron_group_and_bit_failure_log(self):
        scene = build_scene(
            load_config(NAVAIR_CONFIG), load_scenario(NAVAIR_SCENARIO), MATERIAL
        )
        assert [d["id"] for d in scene["devices"]][:2] == ["169801", "169802"]
        assert scene["group"]["value"] == "VRM-30"
        by_id = {d["id"]: d for d in scene["devices"]}
        assert by_id["169801"]["in_scope"] and by_id["169804"]["in_scope"]
        assert by_id["169804"]["attrs"]["squadron"] == "VRM-30"
        types = [c["type"] for c in scene["components"]]
        assert types[0] == "datalink-terminal" and types[-1] == "mission-computer"
        f = scene["fault"]
        assert f["component_id"] == "CDU-804"
        assert f["reason"] == "CDU-804: post-load BIT failed on MIL-STD-1553 bus"
        assert f["rollback"] == [
            "flight-control-computer",
            "comm-nav-radio",
            "datalink-terminal",
        ]

    def test_other_platforms_use_their_own_fault_and_icon(self):
        config = load_config(NAVAIR_CONFIG)
        mh = build_scene(
            config, load_scenario(NAVAIR_SCENARIOS["navair-mh60r.html"]), MATERIAL
        )
        assert mh["icon"] == "helicopter" and mh["industry"]["system_type"] == "mh-60r"
        assert mh["fault"]["component_id"] == "ESM-604"
        assert mh["fault"]["rollback"] == [
            "acoustic-processor",
            "radar-processor",
            "datalink-terminal",
        ]
        mq = build_scene(
            config, load_scenario(NAVAIR_SCENARIOS["navair-mq25.html"]), MATERIAL
        )
        assert mq["icon"] == "uas" and mq["fault"]["component_id"] == "ARS-402"
        assert mq["fault"]["rollback"][0] == "nav-gps-ins"
        html = render_html(mh)
        assert "function helicopter(" in html and "function uas(" in html


class TestValidation:
    def test_unknown_canary_is_rejected(self):
        scenario = load_scenario(LEO_SCENARIO)
        scenario["canary"] = "SAT-LEO-099"
        with pytest.raises(ValueError, match="canary"):
            build_scene(load_config(LEO_CONFIG), scenario, MATERIAL)

    def test_fault_must_touch_a_changed_component(self):
        scenario = load_scenario(DD_SCENARIO)
        scenario["fault"] = {"device": "A-0421", "component_type": "esc"}
        with pytest.raises(ValueError, match="does not change"):
            build_scene(load_config(DD_CONFIG), scenario, MATERIAL)


class TestRenderAndCli:
    def test_html_embeds_scene_engine_and_story(self, leo_scene):
        html = render_html(leo_scene)
        assert "<title>" + leo_scene["title"] in html
        assert "const SCENE = {" in html
        assert "function startPlayer(" in html and "function buildStory(" in html
        assert "function satellite(" in html
        assert "{{" not in html  # every placeholder replaced
        assert "SAT-LEO-004" in html

    def test_cli_writes_html_and_json(self, tmp_path):
        out = tmp_path / "leo.html"
        rc = animate_main(
            [
                "-c",
                LEO_CONFIG,
                "-s",
                LEO_SCENARIO,
                "-o",
                str(out),
                "--material-script",
                str(ROOT / "scripts" / "create-orchestrator-material.sh"),
            ]
        )
        assert rc == 0 and out.stat().st_size > 50_000
        scene_file = tmp_path / "leo.json"
        animate_main(["-c", LEO_CONFIG, "-s", LEO_SCENARIO, "-o", str(scene_file)])
        scene = json.loads(scene_file.read_text())
        assert scene["industry"]["system_type"] == "leo-bus-v2"

    def test_committed_animations_are_up_to_date(self):
        """docs/animations/*.html must be regenerated when the config, the
        scenario, the engine or the story change."""
        for cfg, scn, out in (
            (LEO_CONFIG, LEO_SCENARIO, "leo-constellation.html"),
            (DD_CONFIG, DD_SCENARIO, "drone-dominance.html"),
            *[(NAVAIR_CONFIG, s, h) for h, s in NAVAIR_SCENARIOS.items()],
        ):
            scene = build_scene(load_config(cfg), load_scenario(scn), MATERIAL)
            expected = render_html(scene)
            committed = (ROOT / "docs" / "animations" / out).read_text(encoding="utf-8")
            assert (
                committed == expected
            ), f"{out} is stale: run mender-simulator animate"

    def test_scenario_yaml_documents_its_command(self):
        for scn in (LEO_SCENARIO, DD_SCENARIO, *NAVAIR_SCENARIOS.values()):
            text = Path(scn).read_text()
            assert "mender-simulator animate" in text
            assert isinstance(yaml.safe_load(text), dict)
