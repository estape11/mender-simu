"""Configuration loading and validation utilities."""

import json
import yaml
import logging
from pathlib import Path
from typing import Dict, Any
from dataclasses import dataclass, field

MENDER_CONF_PATH = "/etc/mender/mender.conf"

logger = logging.getLogger(__name__)


@dataclass
class ServerConfig:
    """Server configuration."""

    url: str
    tenant_token: str
    poll_interval: int = 30
    personal_access_token: str = ""


ADDON_NAMES = ("configure", "monitor", "troubleshoot")


@dataclass
class AddonConfig:
    """One Mender add-on (Configure, Monitor, Troubleshoot) in the simulator.

    ``industries`` restricts the add-on to those industry names; empty means
    every enabled industry. ``options`` keeps the add-on specific keys.
    """

    enabled: bool = False
    industries: list = field(default_factory=list)
    options: Dict[str, Any] = field(default_factory=dict)

    def applies_to(self, industry_name: str) -> bool:
        """True when the add-on is active for ``industry_name``."""
        if not self.enabled:
            return False
        return not self.industries or industry_name in self.industries


@dataclass
class AddonsConfig:
    """The three add-ons, all off by default (see docs/addons-simulation.md)."""

    configure: AddonConfig = field(default_factory=AddonConfig)
    monitor: AddonConfig = field(default_factory=AddonConfig)
    troubleshoot: AddonConfig = field(default_factory=AddonConfig)

    def get(self, name: str) -> AddonConfig:
        return getattr(self, name)


@dataclass
class SimulatorConfig:
    """Simulator settings."""

    success_rate: float = 0.8
    log_file: str = "simulator.log"
    log_level: str = "INFO"
    database_path: str = "devices.db"
    # Deterministic failures for live demos (System tier): each entry is
    # {device_id, component_type, times=1, artifact_name=""}; see
    # docs/demo-atec-plan.md §4.3.
    fault_injection: list = field(default_factory=list)
    addons: AddonsConfig = field(default_factory=AddonsConfig)


VALID_TIERS = ("standard", "system", "micro")


@dataclass
class IndustryConfig:
    """Industry profile configuration."""

    name: str
    enabled: bool
    count: int
    bandwidth_kbps: int
    id_prefix: str
    id_format: str
    inventory: Dict[str, Any]
    preauth: bool = True
    tier: str = "standard"
    system_type: str = ""
    components: list = field(default_factory=list)
    # Code profile to use (identity, static attrs, telemetry). Defaults to
    # the industry name; lets several industries share one profile (e.g.
    # the three drone types of the ATEC demo all use "uas_system").
    profile: str = ""
    extra_config: Dict[str, Any] = field(default_factory=dict)

    @property
    def profile_key(self) -> str:
        """Name of the code profile that drives this industry."""
        return self.profile or self.name


@dataclass
class Config:
    """Main configuration container."""

    server: ServerConfig
    simulator: SimulatorConfig
    industries: Dict[str, IndustryConfig]
    error_messages: list


def load_config(config_path: str = "config/config.yaml") -> Config:
    """
    Load and validate configuration from YAML file.

    Args:
        config_path: Path to configuration file

    Returns:
        Validated Config object

    Raises:
        FileNotFoundError: If config file doesn't exist
        ValueError: If config is invalid
    """
    path = Path(config_path)
    if not path.exists():
        raise FileNotFoundError(f"Configuration file not found: {config_path}")

    with open(path, "r") as f:
        raw_config = yaml.safe_load(f)

    # Parse server config, falling back to /etc/mender/mender.conf
    server_data = raw_config.get("server", {})
    mender_conf = _load_mender_conf()
    server = ServerConfig(
        url=server_data.get("url")
        or mender_conf.get("ServerURL", "https://hosted.mender.io"),
        tenant_token=server_data.get("tenant_token")
        or mender_conf.get("TenantToken", ""),
        poll_interval=server_data.get("poll_interval", 30),
        personal_access_token=server_data.get("personal_access_token", ""),
    )

    # Parse simulator config
    sim_data = raw_config.get("simulator", {})
    simulator = SimulatorConfig(
        success_rate=sim_data.get("success_rate", 0.8),
        log_file=sim_data.get("log_file", "simulator.log"),
        log_level=sim_data.get("log_level", "INFO"),
        database_path=sim_data.get("database_path", "devices.db"),
        fault_injection=sim_data.get("fault_injection") or [],
        addons=_parse_addons(sim_data.get("addons") or {}),
    )

    # Parse industry profiles
    industries = {}
    for name, data in raw_config.get("industries", {}).items():
        # Extract known fields
        known_fields = {
            "enabled",
            "preauth",
            "count",
            "bandwidth_kbps",
            "id_prefix",
            "id_format",
            "inventory",
            "tier",
            "system_type",
            "components",
            "profile",
        }
        extra = {k: v for k, v in data.items() if k not in known_fields}

        industries[name] = IndustryConfig(
            name=name,
            enabled=data.get("enabled", False),
            count=data.get("count", 10),
            bandwidth_kbps=data.get("bandwidth_kbps", 500),
            id_prefix=data.get("id_prefix", "DEV"),
            id_format=data.get("id_format", "DEV-{serial}"),
            inventory=data.get("inventory", {}),
            preauth=data.get("preauth", True),
            tier=data.get("tier", "standard"),
            system_type=data.get("system_type", ""),
            components=data.get("components", []),
            profile=data.get("profile", ""),
            extra_config=extra,
        )

    # Error messages
    error_messages = raw_config.get("error_messages", ["Unknown error during update"])

    config = Config(
        server=server,
        simulator=simulator,
        industries=industries,
        error_messages=error_messages,
    )

    _validate_config(config)
    logger.info(f"Configuration loaded from {config_path}")

    return config


def _parse_addons(data: Any) -> AddonsConfig:
    """Parse ``simulator.addons`` ({configure|monitor|troubleshoot: {...}})."""
    if not isinstance(data, dict):
        raise ValueError("simulator.addons must be a mapping")
    unknown = sorted(set(data) - set(ADDON_NAMES))
    if unknown:
        raise ValueError(
            f"simulator.addons: unknown add-on(s) {', '.join(unknown)} "
            f"(valid: {', '.join(ADDON_NAMES)})"
        )
    addons = AddonsConfig()
    for name in ADDON_NAMES:
        entry = data.get(name)
        if entry is None:
            continue
        if not isinstance(entry, dict):
            raise ValueError(f"simulator.addons.{name} must be a mapping")
        industries = entry.get("industries") or []
        if not isinstance(industries, list) or not all(
            isinstance(i, str) for i in industries
        ):
            raise ValueError(
                f"simulator.addons.{name}.industries must be a list of names"
            )
        options = {k: v for k, v in entry.items() if k not in ("enabled", "industries")}
        setattr(
            addons,
            name,
            AddonConfig(
                enabled=bool(entry.get("enabled", False)),
                industries=list(industries),
                options=options,
            ),
        )
    return addons


def _load_mender_conf() -> Dict[str, Any]:
    """Load fallback values from /etc/mender/mender.conf if it exists."""
    path = Path(MENDER_CONF_PATH)
    if not path.exists():
        return {}
    try:
        with open(path, "r") as f:
            data = json.load(f)
        logger.info(f"Loaded fallback config from {MENDER_CONF_PATH}")
        return data
    except (json.JSONDecodeError, OSError) as e:
        logger.warning(f"Failed to read {MENDER_CONF_PATH}: {e}")
        return {}


def _validate_config(config: Config) -> None:
    """Validate configuration values."""
    if not config.server.url:
        raise ValueError("Server URL is required")

    if (
        not config.server.tenant_token
        or config.server.tenant_token == "YOUR_TENANT_TOKEN_HERE"
    ):
        logger.warning("Tenant token not configured - authentication will fail")

    if not config.server.personal_access_token:
        logger.warning(
            "personal_access_token not configured - device "
            "preauthorization is disabled. "
            "New devices will require manual acceptance in the Mender UI."
        )

    if config.server.poll_interval < 5:
        raise ValueError("Poll interval must be at least 5 seconds")

    if not 0 <= config.simulator.success_rate <= 1:
        raise ValueError("Success rate must be between 0 and 1")

    _validate_fault_injection(config.simulator.fault_injection)
    _validate_addons(config)

    for industry in config.industries.values():
        if industry.tier not in VALID_TIERS:
            raise ValueError(
                f"Industry '{industry.name}': invalid tier '{industry.tier}' "
                f"(valid: {', '.join(VALID_TIERS)})"
            )
        if industry.tier == "system" and not industry.system_type:
            raise ValueError(
                f"Industry '{industry.name}': tier 'system' requires system_type"
            )
        if industry.tier == "system":
            if not industry.components:
                raise ValueError(
                    f"Industry '{industry.name}': tier 'system' requires at "
                    "least one component"
                )
            marked = sum(1 for c in industry.components if c.get("system_component"))
            if marked > 1:
                raise ValueError(
                    f"Industry '{industry.name}': at most one component may be "
                    "system_component (orchestrator >= 1.0.0 requires exactly "
                    "one rootfs-image component per topology)"
                )
            # count > 1 without {n} in id_format produces colliding component
            # ids that silently overwrite each other — require the placeholder.
            for c in industry.components:
                if c.get("count", 1) > 1 and "{n}" not in c.get("id_format", ""):
                    raise ValueError(
                        f"Industry '{industry.name}': component "
                        f"'{c.get('component_type')}' has count > 1 but its "
                        "id_format has no '{n}' placeholder (ids would collide)"
                    )
            # Without an explicit mark the first component is the default
            # system component — unless it explicitly opts out, which would
            # leave the topology without one (the GA server rejects that
            # inventory with a 500).
            if marked == 0 and industry.components[0].get("system_component") is False:
                raise ValueError(
                    f"Industry '{industry.name}': exactly one component must "
                    "be the system_component"
                )

    enabled_industries = [i for i in config.industries.values() if i.enabled]
    if not enabled_industries:
        logger.warning("No industries are enabled")


def _validate_addons(config: Config) -> None:
    """Add-ons may only be restricted to industries that exist in the config."""
    for name in ADDON_NAMES:
        addon = config.simulator.addons.get(name)
        missing = [i for i in addon.industries if i not in config.industries]
        if missing:
            raise ValueError(
                f"simulator.addons.{name}.industries: unknown industry "
                f"{', '.join(missing)}"
            )
    _validate_monitor_options(config.simulator.addons.monitor.options)
    _validate_troubleshoot_options(config.simulator.addons.troubleshoot.options)


def _validate_troubleshoot_options(options: Dict[str, Any]) -> None:
    """``max_devices`` / ``max_shells`` >= 1, ``reconnect_max_s`` > 0, bool flag."""
    for key in ("max_devices", "max_shells"):
        value = options.get(key, 1)
        if isinstance(value, bool) or not isinstance(value, int) or value < 1:
            raise ValueError(
                f"simulator.addons.troubleshoot.{key} must be an integer >= 1"
            )
    reconnect = options.get("reconnect_max_s", 1)
    if (
        isinstance(reconnect, bool)
        or not isinstance(reconnect, (int, float))
        or reconnect <= 0
    ):
        raise ValueError(
            "simulator.addons.troubleshoot.reconnect_max_s must be a number > 0"
        )
    if not isinstance(options.get("file_transfer", True), bool):
        raise ValueError("simulator.addons.troubleshoot.file_transfer must be a bool")


def _validate_monitor_options(options: Dict[str, Any]) -> None:
    """``incident_rate`` in [0, 1], ``recovery_polls`` >= 1, ``incidents`` list."""
    rate = options.get("incident_rate", 0.0)
    if (
        isinstance(rate, bool)
        or not isinstance(rate, (int, float))
        or not 0 <= rate <= 1
    ):
        raise ValueError(
            "simulator.addons.monitor.incident_rate must be between 0 and 1"
        )
    polls = options.get("recovery_polls", 1)
    if isinstance(polls, bool) or not isinstance(polls, int) or polls < 1:
        raise ValueError(
            "simulator.addons.monitor.recovery_polls must be an integer >= 1"
        )
    incidents = options.get("incidents") or []
    if not isinstance(incidents, list):
        raise ValueError("simulator.addons.monitor.incidents must be a list")
    for i, entry in enumerate(incidents):
        if not isinstance(entry, dict):
            raise ValueError(f"monitor.incidents[{i}]: each entry must be a mapping")
        if not entry.get("device_id"):
            raise ValueError(f"monitor.incidents[{i}]: device_id is required")
        if not entry.get("check"):
            raise ValueError(f"monitor.incidents[{i}]: check is required")
        for key in ("after_polls", "recovery_polls", "times"):
            value = entry.get(key)
            if value is None:
                continue
            if isinstance(value, bool) or not isinstance(value, int) or value < 1:
                raise ValueError(
                    f"monitor.incidents[{i}]: {key} must be an integer >= 1 "
                    f"(got {value!r})"
                )


def _validate_fault_injection(entries: list) -> None:
    """Validate the simulator.fault_injection list (System tier demos)."""
    if not isinstance(entries, list):
        raise ValueError("simulator.fault_injection must be a list")
    for i, entry in enumerate(entries):
        if not isinstance(entry, dict):
            raise ValueError(f"fault_injection[{i}]: each entry must be a mapping")
        if not entry.get("device_id"):
            raise ValueError(f"fault_injection[{i}]: device_id is required")
        if not entry.get("component_type"):
            raise ValueError(f"fault_injection[{i}]: component_type is required")
        times = entry.get("times", 1)
        if not isinstance(times, int) or isinstance(times, bool) or times < 1:
            raise ValueError(
                f"fault_injection[{i}]: times must be an integer >= 1 "
                f"(got {times!r})"
            )


def get_enabled_industries(config: Config) -> Dict[str, IndustryConfig]:
    """Get only enabled industry profiles."""
    return {
        name: industry
        for name, industry in config.industries.items()
        if industry.enabled
    }
