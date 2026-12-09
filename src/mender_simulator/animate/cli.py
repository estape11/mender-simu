"""``mender-simulator animate`` / ``python -m mender_simulator.animate``."""

import argparse
import json
import sys
from pathlib import Path
from typing import List, Optional

from ..utils.config import load_config
from .scene import build_scene, load_scenario, render_html

DEFAULT_MATERIAL_SCRIPT = "scripts/create-orchestrator-material.sh"


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        prog="mender-simulator animate",
        description="Generate a demo animation (HTML) from a simulator config "
        "and a scenario YAML",
    )
    parser.add_argument("-c", "--config", required=True, help="simulator config YAML")
    parser.add_argument("-s", "--scenario", required=True, help="scenario YAML")
    parser.add_argument("-o", "--out", required=True, help="output .html (or .json)")
    parser.add_argument(
        "--material-script",
        default=DEFAULT_MATERIAL_SCRIPT,
        help="create-orchestrator-material.sh, for the component update order "
        f"(default: {DEFAULT_MATERIAL_SCRIPT}; config order when missing)",
    )
    args = parser.parse_args(argv)

    config = load_config(args.config)
    scenario = load_scenario(args.scenario)
    script = Path(args.material_script)
    material = script.read_text(encoding="utf-8") if script.is_file() else None
    scene = build_scene(config, scenario, material)

    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    if out.suffix == ".json":
        out.write_text(json.dumps(scene, indent=1, ensure_ascii=False), "utf-8")
    else:
        out.write_text(render_html(scene), "utf-8")
    n = len(scene["devices"])
    print(
        f"{out}: {n} {scene['nouns']} · {len(scene['components'])} components · "
        f"{scene['release']['manifest_from']} -> {scene['release']['manifest_to']} "
        f"({len(scene['release']['changed'])} change) · {scene['duration']:.0f} s"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
