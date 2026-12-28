"""Configure add-on: configuration deployments and the device configuration.

How a configuration reaches a device (verified against mender-server):

* The UI/API stores the desired configuration and starts a deployment that
  targets that single device. ``deployments/next`` returns it like any other
  deployment; the only hint is the artifact URI, which the server generates
  under ``/api/devices/v1/deployments/download/configuration/...``.
* The artifact is built on the fly: type ``mender-configure``, no payload
  compression, the configuration JSON in ``headers/0000/meta-data`` and
  ``data-partition.mender-configure.version = <artifact_name>`` as provides.
* The real update module stores the JSON under ``/var/lib/mender-configure``
  and supports rollback; an inventory script reports it back with
  ``PUT /api/devices/v1/deviceconfig/configuration``.

This module holds the pure pieces: detection, header parsing and the
initial configuration a device reports before any deployment.
"""

import io
import json
import tarfile
from dataclasses import dataclass
from typing import Any, Dict, Optional, Tuple

from ..client.deployments import Deployment
from ..utils.config import IndustryConfig

#: Update module type of a configuration artifact.
CONFIGURE_UPDATE_TYPE = "mender-configure"

#: Substring the server uses in the download URI of configuration artifacts.
CONFIGURATION_URI_MARKER = "/download/configuration/"

#: Inventory attribute a real client reports after a configuration install.
CONFIGURE_VERSION_ATTR = "data-partition.mender-configure.version"

#: Update module name advertised in inventory (``update_modules``).
CONFIGURE_UPDATE_MODULE = "mender-configure"


class ConfigurationError(Exception):
    """Raised when a configuration artifact cannot be read."""


@dataclass
class ArtifactHeader:
    """What the simulator needs from a `.mender` header: type and meta-data."""

    update_type: str
    meta_data: Dict[str, Any]


def is_configuration_deployment(deployment: Deployment) -> bool:
    """True when the deployment carries a server-generated configuration."""
    return CONFIGURATION_URI_MARKER in (deployment.artifact_uri or "")


def _read_member(tar: tarfile.TarFile, name: str) -> Optional[bytes]:
    member = next((m for m in tar.getmembers() if m.isfile() and m.name == name), None)
    if member is None:
        return None
    return tar.extractfile(member).read()


def read_artifact_header(artifact_bytes: bytes) -> ArtifactHeader:
    """Extract ``type-info`` and ``meta-data`` of payload 0000 from an artifact.

    The outer tar holds ``header.tar`` (gzipped or not); inside it,
    ``headers/0000/type-info`` is ``{"type": "<update module>", ...}`` and
    ``headers/0000/meta-data`` is the module's JSON (the configuration for
    ``mender-configure``).
    """
    try:
        with tarfile.open(fileobj=io.BytesIO(artifact_bytes), mode="r:*") as outer:
            header_member = next(
                (
                    m
                    for m in outer.getmembers()
                    if m.isfile() and m.name.startswith("header.tar")
                ),
                None,
            )
            if header_member is None:
                raise ConfigurationError("Artifact has no header.tar")
            header_bytes = outer.extractfile(header_member).read()
        with tarfile.open(fileobj=io.BytesIO(header_bytes), mode="r:*") as header:
            type_info = _read_member(header, "headers/0000/type-info")
            meta_data = _read_member(header, "headers/0000/meta-data")
    except tarfile.TarError as e:
        raise ConfigurationError(f"Invalid artifact archive: {e}")

    if type_info is None:
        raise ConfigurationError("Artifact header has no headers/0000/type-info")
    try:
        update_type = str(json.loads(type_info.decode("utf-8")).get("type", ""))
        meta = json.loads(meta_data.decode("utf-8")) if meta_data else {}
    except (ValueError, UnicodeDecodeError) as e:
        raise ConfigurationError(f"Invalid artifact header JSON: {e}")
    if not isinstance(meta, dict):
        raise ConfigurationError("Artifact meta-data is not a JSON object")
    return ArtifactHeader(update_type=update_type, meta_data=meta)


def parse_configuration_artifact(artifact_bytes: bytes) -> Dict[str, str]:
    """Return the configuration carried by a ``mender-configure`` artifact."""
    header = read_artifact_header(artifact_bytes)
    if header.update_type != CONFIGURE_UPDATE_TYPE:
        raise ConfigurationError(
            f"expected a {CONFIGURE_UPDATE_TYPE} artifact, got "
            f"'{header.update_type or 'unknown'}'"
        )
    return {k: str(v) for k, v in header.meta_data.items()}


# --------------------------------------------------------------------------- #
# Initial configuration per code profile                                      #
# --------------------------------------------------------------------------- #

#: Keys every device reports (values are strings, as the API requires).
_COMMON_CONFIGURATION: Dict[str, str] = {
    "log_level": "info",
    "telemetry_interval": "60",
    "ntp_server": "pool.ntp.org",
    "timezone": "UTC",
}

#: Profile-specific keys, in the vocabulary of each vertical.
_PROFILE_CONFIGURATION: Dict[str, Dict[str, str]] = {
    "automotive": {"ota_window": "02:00-04:00", "can_bitrate": "500000"},
    "smart_buildings": {"setpoint_c": "21.5", "schedule": "office-hours"},
    "medical": {"alarm_volume": "70", "audit_retention_days": "365"},
    "industrial_iot": {"modbus_poll_ms": "500", "opcua_security": "sign-encrypt"},
    "retail": {"screen_brightness": "80", "store_hours": "09:00-21:00"},
    "ev_charging": {"max_current_a": "32", "idle_fee_minutes": "15"},
    "uas_airframe": {"geofence": "enabled", "rth_altitude_m": "60"},
    "uas_gcs": {"video_bitrate_kbps": "4000", "map_cache_mb": "512"},
    "uas_system": {"geofence": "enabled", "rth_altitude_m": "60"},
    "ugv_system": {"max_speed_kmh": "20", "follow_distance_m": "5"},
    "system_core": {"watchdog_s": "30"},
    "grid_site": {"export_limit_kw": "250", "islanding": "auto"},
    "ev_vehicle": {"charge_limit_pct": "80", "eco_mode": "on"},
    "charging_hub": {"load_balancing": "dynamic", "max_site_kw": "600"},
    "aerospace_system": {"downlink_rate_kbps": "2048", "safe_mode_timeout_s": "900"},
    "naval_aircraft": {"datalink_mode": "link-16", "maintenance_level": "O-level"},
    "navair_lab": {"bench_mode": "sil", "log_retention_days": "30"},
}


def initial_configuration(
    industry: IndustryConfig, profile_key: str, poll_interval: int
) -> Dict[str, str]:
    """Configuration a device reports before any configuration deployment.

    An explicit ``configuration:`` block in the industry config wins over
    the profile defaults; both are merged on top of the common keys.
    """
    config: Dict[str, str] = dict(_COMMON_CONFIGURATION)
    config["telemetry_interval"] = str(poll_interval)
    config.update(_PROFILE_CONFIGURATION.get(profile_key, {}))
    explicit = industry.extra_config.get("configuration") or {}
    if not isinstance(explicit, dict):
        raise ValueError(f"Industry '{industry.name}': configuration must be a mapping")
    config.update({k: str(v) for k, v in explicit.items()})
    return config


def apply_result(
    current: Dict[str, str], new: Dict[str, str], success: bool
) -> Tuple[Dict[str, str], Dict[str, str]]:
    """Configuration after a deployment: (applied, previous)."""
    if success:
        return dict(new), dict(current)
    return dict(current), dict(current)
