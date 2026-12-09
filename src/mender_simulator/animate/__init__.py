"""Animation generator: simulator config + scenario YAML -> demo HTML.

Usage::

    mender-simulator animate --config config/config.leo-demo.yaml \\
        --scenario docs/animations/leo-constellation.yaml \\
        --out docs/animations/leo-constellation.html

See ``docs/animation-generator.md``.
"""

from .scene import build_scene, load_scenario, parse_material_orders, render_html

__all__ = ["build_scene", "load_scenario", "parse_material_orders", "render_html"]
