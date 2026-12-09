"""Build the animation scene (plain data) from a simulator config + scenario.

The scene is everything the story needs to draw the five chapters: the
fleet (ids straight from the industry profile, so they match what the
simulator registers), the components of one system with the real update
order from the material script, the release (which component types change
between the two manifests), the dynamic group of the rollout and the fault
injection with the same log lines the simulator uploads.

The HTML is a template that embeds the scene as JSON next to the shared
engine (engine.js) and the generic story (story.js); it opens with a double
click, no server needed.
"""

import json
import math
import re
from pathlib import Path
from typing import Any, Dict, List, Optional

import yaml

from ..simulation.profiles import IndustryProfile
from ..utils.config import Config, IndustryConfig

HERE = Path(__file__).parent

#: Seconds per changed component during the single-system update (ch3).
STEP_DUR = 2.2
STEP_GAP = 0.4


def load_scenario(path: str) -> Dict[str, Any]:
    with open(path, "r", encoding="utf-8") as fh:
        data = yaml.safe_load(fh) or {}
    if not isinstance(data, dict):
        raise ValueError(f"Scenario {path} must be a YAML mapping")
    return data


def parse_material_orders(script_text: str) -> Dict[str, Dict[str, int]]:
    """Map system_type -> {component_type: order} from the material script.

    The script declares profiles as ``SYSTEM_TYPE="x"`` followed by
    ``COMPONENTS="ctype:prefix:order ..."``; one COMPONENTS line can serve
    several system types (the Drone Dominance case). Profiles whose
    SYSTEM_TYPE is computed (``"$PROFILE"``) are skipped.
    """
    orders: Dict[str, Dict[str, int]] = {}
    pending: List[str] = []
    for line in script_text.splitlines():
        m = re.search(r'SYSTEM_TYPE="([^"$]+)"', line)
        if m:
            pending.append(m.group(1))
            continue
        m = re.search(r'COMPONENTS="([^"]+)"', line)
        if m:
            table: Dict[str, int] = {}
            for triplet in m.group(1).split():
                parts = triplet.split(":")
                if len(parts) == 3 and parts[2].isdigit():
                    table[parts[0]] = int(parts[2])
            for system_type in pending:
                orders[system_type] = table
            pending = []
    return orders


def _pick_industry(config: Config, scenario: Dict[str, Any]) -> IndustryConfig:
    name = scenario.get("industry")
    if name:
        if name not in config.industries:
            raise ValueError(f"industry '{name}' not in config")
        return config.industries[name]
    systems = [
        i for i in config.industries.values() if i.enabled and i.tier == "system"
    ]
    if len(systems) != 1:
        raise ValueError(
            "scenario.industry is required when the config does not enable "
            "exactly one system industry"
        )
    return systems[0]


def _identity_value(industry: IndustryConfig, identity: Dict[str, str]) -> str:
    """The identity attribute the id_format points at (tail_number,
    spacecraft_id, ...), or the first one that is not the MAC."""
    m = re.search(r"\{(\w+)\}", industry.id_format or "")
    if m and m.group(1) in identity:
        return identity[m.group(1)]
    for key, value in identity.items():
        if key != "mac":
            return value
    return next(iter(identity.values()), "")


def _target_version(version: str, release: Dict[str, Any], changed: bool) -> str:
    frm, to = release["from"], release["to"]
    if changed and version.endswith("-" + frm):
        return version[: -len(frm)] + to
    return version


def _attr_values(industry: IndustryConfig, attribute: str) -> Optional[List[str]]:
    """Values the profile can assign to a grouping attribute: a constant from
    inventory (vendor: alpha) or a list from the industry block
    (hw_revisions: [rev-b, rev-c] for hw_revision)."""
    if attribute in industry.inventory:
        return [str(industry.inventory[attribute])]
    for key in (attribute + "s", attribute + "es", attribute):
        value = industry.extra_config.get(key)
        if isinstance(value, list) and value:
            return [str(v) for v in value]
        if isinstance(value, str):
            return [value]
    return None


def build_scene(
    config: Config,
    scenario: Dict[str, Any],
    material_script: Optional[str] = None,
) -> Dict[str, Any]:
    industry = _pick_industry(config, scenario)
    profile = IndustryProfile(industry)

    release = dict(scenario.get("release") or {})
    release.setdefault("from", "v1")
    release.setdefault("to", "v2")
    manifest_from = str(industry.inventory.get("artifact_name", "manifest-v1"))
    release.setdefault("manifest_from", manifest_from)
    release.setdefault("manifest_to", _target_version(manifest_from, release, True))
    changed_cfg = release.get("changed", "all")

    # ---- components of one system (ids from device 0 as the template)
    orders = parse_material_orders(material_script) if material_script else {}
    order_table = orders.get(industry.system_type, {})
    specs = industry.components
    components: List[Dict[str, Any]] = []
    for i, spec in enumerate(specs):
        ctype = spec.get("component_type", "component")
        changed = changed_cfg == "all" or ctype in (changed_cfg or [])
        frm = spec.get("initial_version", "v1")
        attrs = spec.get("attrs", {})
        sub = (scenario.get("component_subs") or {}).get(ctype)
        if not sub:
            sub = (
                " · ".join(
                    f"{k}: {v}" for k, v in attrs.items() if isinstance(v, (str, int))
                )
                or ctype
            )
        components.append(
            {
                "type": ctype,
                "id_format": spec.get("id_format", "C-{site_id}-{n}"),
                "count": spec.get("count", 1),
                "order": order_table.get(ctype, (i + 1) * 10),
                "from": frm,
                "to": _target_version(frm, release, changed),
                "changed": changed and _target_version(frm, release, True) != frm,
                "bus": str(attrs.get("bus", "")),
                "sub": sub,
                "system_component": bool(spec.get("system_component")),
            }
        )
    if not any(c["system_component"] for c in components) and components:
        components[0]["system_component"] = True
    components.sort(key=lambda c: c["order"])
    release["changed"] = [c["type"] for c in components if c["changed"]]
    host = next(c for c in components if c["system_component"])

    # ---- fleet
    group = dict(scenario.get("group") or {})
    attribute = group.get("attribute")
    values = (_attr_values(industry, attribute) if attribute else None) or [
        str(group.get("value", ""))
    ]
    if attribute:
        group.setdefault("value", values[0])
        group.setdefault("label", f"{attribute} = {group['value']}")
    card_attrs = scenario.get("card_attributes") or ([attribute] if attribute else [])

    fault = dict(scenario.get("fault") or {})
    if not fault and config.simulator.fault_injection:
        fi = config.simulator.fault_injection[0]
        fault = {"device": fi["device_id"], "component_type": fi["component_type"]}

    devices: List[Dict[str, Any]] = []
    for index in range(industry.count):
        identity = profile.generate_device_identity(index)
        dev_id = _identity_value(industry, identity)
        comps = profile.generate_components(index)
        by_type: Dict[str, str] = {}
        for cid, comp in comps.items():
            by_type.setdefault(comp["component_type"], cid)
        card: Dict[str, str] = {}
        for a in card_attrs:
            vals = _attr_values(industry, a) or ["?"]
            card[a] = vals[index % len(vals)]
        devices.append(
            {
                "id": dev_id,
                "index": index,
                "attrs": card,
                "components": by_type,
                "component_ids": list(comps.keys()),
                "in_scope": True,
            }
        )
    ids = {d["id"] for d in devices}

    canary = scenario.get("canary") or devices[0]["id"]
    if canary not in ids:
        raise ValueError(f"canary '{canary}' is not in the fleet")
    if fault:
        if fault.get("device") not in ids:
            raise ValueError(f"fault device '{fault.get('device')}' not in fleet")
        if fault.get("component_type") not in {c["type"] for c in components}:
            raise ValueError(f"fault component_type '{fault.get('component_type')}'")

    # The simulator assigns grouping attributes at random; the story needs the
    # canary and the faulty device inside the rollout group, so they are
    # forced in (the other devices alternate over the configured values).
    if attribute:
        for d in devices:
            if d["id"] in (canary, fault.get("device")):
                d["attrs"][attribute] = str(group["value"])
            d["in_scope"] = d["attrs"].get(attribute) == str(group["value"])
    group["size"] = group_size = sum(1 for d in devices if d["in_scope"])

    # ---- fault: same log lines the simulator uploads on failure
    if fault:
        fdev = next(d for d in devices if d["id"] == fault["device"])
        fcomp = next(c for c in components if c["type"] == fault["component_type"])
        fault["component_id"] = fdev["components"][fcomp["type"]]
        if not fault.get("reason"):
            comps = profile.generate_components(fdev["index"])
            fault["reason"] = profile.component_failure_reason(
                fault["component_id"], comps.get(fault["component_id"], {})
            )
        if not fcomp["changed"]:
            raise ValueError(
                f"fault component '{fcomp['type']}' does not change in this release"
            )
        changed = [c for c in components if c["changed"]]
        before = changed[: changed.index(fcomp)]
        log: List[List[str]] = [
            ["info", f"Installing manifest {release['manifest_to']}"]
        ]
        for c in before:
            cid = fdev["components"][c["type"]]
            log.append(["info", f"Component {cid} ({c['type']}) updated to {c['to']}"])
        if fault["reason"]:
            log.append(
                ["error", f"##### [{fcomp['type']}-interface] {fault['reason']}"]
            )
        log.append(
            ["error", f"##### [{fcomp['type']}-interface] Failing ArtifactCommit"]
        )
        log.append(
            [
                "error",
                f"Update failed: component {fault['component_id']} "
                f"({fcomp['type']}) did not commit {fcomp['to']}",
            ]
        )
        for c in reversed(before):
            cid = fdev["components"][c["type"]]
            log.append(
                [
                    "info",
                    f"Rollback: component {cid} ({c['type']}) restored to {c['from']}",
                ]
            )
        fault["log"] = log
        fault["rollback"] = [c["type"] for c in reversed(before)]

    # ---- timeline (seconds); the story and the player share it
    n_changed = max(1, len(release["changed"]))
    c3_start = 22.0
    canary_start = c3_start + 5.0
    canary_end = canary_start + n_changed * (STEP_DUR + STEP_GAP)
    c4_start = math.ceil(canary_end + 4.0)
    # Rollout: each device applies the manifest in device_dur seconds, one
    # starting every 0.5 s; the faulty one is redeployed at redeploy_at and
    # must finish before the record chapter.
    device_dur = n_changed * 0.9 + 1.0
    rollout_start = c4_start + 2.0
    redeploy_at = max(c4_start + 10.0, rollout_start + 0.5 * group_size + 1.0)
    c5_start = math.ceil(max(c4_start + 18.0, redeploy_at + device_dur + 2.0))
    duration = c5_start + 10.0
    timeline = {
        "canary_start": canary_start,
        "canary_end": canary_end,
        "step_dur": STEP_DUR,
        "step_gap": STEP_GAP,
        "rollout_start": rollout_start,
        "device_dur": device_dur,
        "redeploy_at": redeploy_at,
    }
    labels = scenario.get("chapter_labels") or {}
    chapters = [
        {"key": "all", "label": "Full story", "a": 0, "b": duration},
        {"key": "c1", "label": labels.get("c1", "1 · The fleet"), "a": 0, "b": 12},
        {
            "key": "c2",
            "label": labels.get("c2", "2 · Anatomy of a system"),
            "a": 12,
            "b": c3_start,
        },
        {
            "key": "c3",
            "label": labels.get("c3", "3 · One system, one manifest"),
            "a": c3_start,
            "b": c4_start,
        },
        {
            "key": "c4",
            "label": labels.get("c4", "4 · Rollout by group"),
            "a": c4_start,
            "b": c5_start,
        },
        {
            "key": "c5",
            "label": labels.get("c5", "5 · The record"),
            "a": c5_start,
            "b": duration,
        },
    ]

    noun = scenario.get("device_label", "device")
    scene = {
        "title": scenario.get("title", f"{industry.system_type} · Mender Orchestrator"),
        "subtitle": scenario.get("subtitle", ""),
        "brand_sub": scenario.get("brand_sub", industry.system_type),
        "icon": scenario.get("icon", "generic"),
        "noun": noun,
        "nouns": scenario.get("device_label_plural", noun + "s"),
        "industry": {
            "name": industry.name,
            "system_type": industry.system_type,
            "count": industry.count,
            "bandwidth_kbps": industry.bandwidth_kbps,
            "device_type": str(industry.inventory.get("device_type", "")),
        },
        "release": release,
        "host_lines": scenario.get("host_lines")
        or [
            f"{host['type']} · host",
            f"{industry.inventory.get('device_type', '')} · runs mender-client "
            "+ Orchestrator",
            "rootfs A/B · the only part that talks to the server",
        ],
        "components": components,
        "devices": devices,
        "canary": canary,
        "group": group,
        "fault": fault,
        "facts": scenario.get("facts") or [],
        "record": scenario.get("record") or {},
        "captions": scenario.get("captions") or {},
        "duration": duration,
        "timeline": timeline,
        "chapters": chapters,
    }
    return scene


def render_html(scene: Dict[str, Any]) -> str:
    template = (HERE / "template.html").read_text(encoding="utf-8")
    engine = (HERE / "engine.js").read_text(encoding="utf-8")
    story = (HERE / "story.js").read_text(encoding="utf-8")
    scene_json = json.dumps(scene, ensure_ascii=False).replace("</", "<\\/")
    return (
        template.replace("{{TITLE}}", scene["title"])
        .replace("{{SCENE_JSON}}", scene_json)
        .replace("{{ENGINE}}", engine)
        .replace("{{STORY}}", story)
    )
