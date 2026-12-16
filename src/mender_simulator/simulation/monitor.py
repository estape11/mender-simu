"""Monitor add-on: checks per profile and the incident engine.

The real add-on (`mender-monitor`) runs *checks* of three subsystems:
``service`` (a systemd unit must be running), ``log`` (a pattern in a log
file or stream) and ``dbus`` (a D-Bus signal). It publishes the list of
checks to the server and sends a ``CRITICAL`` alert when a check fires and
an ``OK`` alert when it recovers (service back, pattern expired).

Here the checks are invented per code profile, in the vocabulary of each
vertical, and the engine opens incidents either at random (``incident_rate``
per poll) or on demand (``incidents`` in the config, like
``fault_injection``). Everything is pure: the simulator sends what the
engine returns.
"""

import random
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Dict, Iterable, List, Optional

#: Check subsystems, as `mender-monitorctl create <subsystem> ...` names them.
TYPE_SERVICE = "service"
TYPE_LOG = "log"
TYPE_DBUS = "dbus"

LEVEL_CRITICAL = "CRITICAL"
LEVEL_OK = "OK"

#: Default probability (per poll and check) of a random incident.
DEFAULT_INCIDENT_RATE = 0.0
#: Default polls an incident stays CRITICAL before the OK alert.
DEFAULT_RECOVERY_POLLS = 3


@dataclass
class MonitorCheck:
    """One check of a subsystem; ``params`` is what the subsystem needs."""

    name: str
    type: str
    params: Dict[str, str] = field(default_factory=dict)

    def as_config(self) -> Dict[str, str]:
        """Entry for ``POST /devicemonitor/config``."""
        return {"name": self.name, "type": self.type, "status": "enabled"}


#: Checks every device runs (the add-on installs next to mender-connect).
_COMMON_CHECKS: List[MonitorCheck] = [
    MonitorCheck("mender-connect", TYPE_SERVICE, {"unit": "mender-connect.service"}),
    MonitorCheck(
        "mender-auth-dbus",
        TYPE_DBUS,
        {"watch": "type='signal',interface='io.mender.Authentication1'"},
    ),
]

#: Profile-specific checks: one service and one log pattern per vertical.
_PROFILE_CHECKS: Dict[str, List[MonitorCheck]] = {
    "automotive": [
        MonitorCheck("telematics-agent", TYPE_SERVICE),
        MonitorCheck(
            "can-bus", TYPE_LOG, {"pattern": "bus-off", "file": "/var/log/can.log"}
        ),
    ],
    "smart_buildings": [
        MonitorCheck("bacnet-gateway", TYPE_SERVICE),
        MonitorCheck(
            "hvac-setpoint",
            TYPE_LOG,
            {"pattern": "setpoint deviation", "file": "/var/log/hvac.log"},
        ),
    ],
    "medical": [
        MonitorCheck("vitals-collector", TYPE_SERVICE),
        MonitorCheck(
            "sensor-fault",
            TYPE_LOG,
            {"pattern": "sensor fault", "file": "/var/log/alarms.log"},
        ),
    ],
    "industrial_iot": [
        MonitorCheck("modbus-poller", TYPE_SERVICE),
        MonitorCheck(
            "opcua-link",
            TYPE_LOG,
            {"pattern": "connection refused", "file": "/var/log/opcua.log"},
        ),
    ],
    "retail": [
        MonitorCheck("pos-sync", TYPE_SERVICE),
        MonitorCheck(
            "printer", TYPE_LOG, {"pattern": "paper jam", "file": "/var/log/pos.log"}
        ),
    ],
    "ev_charging": [
        MonitorCheck("ocpp-client", TYPE_SERVICE),
        MonitorCheck(
            "charge-controller",
            TYPE_LOG,
            {"pattern": "overcurrent", "file": "/var/log/charger.log"},
        ),
    ],
    "uas_airframe": [
        MonitorCheck("flight-controller", TYPE_SERVICE),
        MonitorCheck(
            "telemetry-link",
            TYPE_LOG,
            {"pattern": "link lost", "file": "/var/log/mavlink.log"},
        ),
    ],
    "uas_gcs": [
        MonitorCheck("gcs-video", TYPE_SERVICE),
        MonitorCheck(
            "datalink",
            TYPE_LOG,
            {"pattern": "packet loss", "file": "/var/log/datalink.log"},
        ),
    ],
    "uas_system": [
        MonitorCheck("flight-controller", TYPE_SERVICE),
        MonitorCheck(
            "telemetry-link",
            TYPE_LOG,
            {"pattern": "link lost", "file": "/var/log/mavlink.log"},
        ),
    ],
    "ugv_system": [
        MonitorCheck("nav-stack", TYPE_SERVICE),
        MonitorCheck(
            "motor-controller",
            TYPE_LOG,
            {"pattern": "overtemp", "file": "/var/log/motor.log"},
        ),
    ],
    "system_core": [
        MonitorCheck("gateway-agent", TYPE_SERVICE),
        MonitorCheck(
            "syslog-errors", TYPE_LOG, {"pattern": "ERROR", "file": "/var/log/syslog"}
        ),
    ],
    "grid_site": [
        MonitorCheck("scada-agent", TYPE_SERVICE),
        MonitorCheck(
            "inverter",
            TYPE_LOG,
            {"pattern": "inverter fault", "file": "/var/log/scada.log"},
        ),
    ],
    "ev_vehicle": [
        MonitorCheck("vehicle-gateway", TYPE_SERVICE),
        MonitorCheck(
            "bms", TYPE_LOG, {"pattern": "cell imbalance", "file": "/var/log/bms.log"}
        ),
    ],
    "charging_hub": [
        MonitorCheck("load-balancer", TYPE_SERVICE),
        MonitorCheck(
            "ocpp", TYPE_LOG, {"pattern": "timeout", "file": "/var/log/ocpp.log"}
        ),
    ],
    "aerospace_system": [
        MonitorCheck("obc-flight-sw", TYPE_SERVICE),
        MonitorCheck(
            "adcs",
            TYPE_LOG,
            {"pattern": "reaction wheel saturation", "file": "/var/log/adcs.log"},
        ),
    ],
    "naval_aircraft": [
        MonitorCheck("mission-computer", TYPE_SERVICE),
        MonitorCheck(
            "hums", TYPE_LOG, {"pattern": "exceedance", "file": "/var/log/hums.log"}
        ),
    ],
    "navair_lab": [
        MonitorCheck("sil-runner", TYPE_SERVICE),
        MonitorCheck(
            "bench-tests",
            TYPE_LOG,
            {"pattern": "test failure", "file": "/var/log/bench.log"},
        ),
    ],
}


def checks_for_profile(profile_key: str) -> List[MonitorCheck]:
    """Checks a device of ``profile_key`` runs (common + profile ones)."""
    return list(_COMMON_CHECKS) + list(_PROFILE_CHECKS.get(profile_key, []))


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _service_alert(
    check: MonitorCheck, critical: bool, timestamp: str
) -> Dict[str, Any]:
    unit = check.params.get("unit", f"{check.name}.service")
    if critical:
        return {
            "name": f"Service {check.name} is not running",
            "level": LEVEL_CRITICAL,
            "timestamp": timestamp,
            "subject": {
                "name": check.name,
                "type": TYPE_SERVICE,
                "status": "not-running",
                "details": {
                    "description": (
                        f"systemd unit {unit} is not active: main process exited"
                    )
                },
            },
        }
    return {
        "name": f"Service {check.name} running",
        "level": LEVEL_OK,
        "timestamp": timestamp,
        "subject": {
            "name": check.name,
            "type": TYPE_SERVICE,
            "status": "running",
            "details": {"description": f"systemd unit {unit} is active again"},
        },
    }


def _log_lines(check: MonitorCheck, first_line: int, stamp: str) -> Dict[str, Any]:
    """Synthetic context lines around the matching one, like the real add-on."""
    pattern = check.params.get("pattern", "ERROR")
    tag = check.name
    before = [
        f"{stamp} {tag}[412]: heartbeat ok",
        f"{stamp} {tag}[412]: sampling interval 1000 ms",
        f"{stamp} {tag}[412]: state nominal",
    ]
    matching = f"{stamp} {tag}[412]: {pattern.upper()} detected, entering degraded mode"
    after = [
        f"{stamp} {tag}[412]: retry 1/3 scheduled",
        f"{stamp} {tag}[412]: watchdog armed (30 s)",
    ]
    n = first_line
    lines_before = []
    for data in before:
        lines_before.append({"line_number": n, "data": data})
        n += 1
    line_matching = {"line_number": n, "data": matching}
    n += 1
    lines_after = []
    for data in after:
        lines_after.append({"line_number": n, "data": data})
        n += 1
    return {
        "lines_before": lines_before,
        "line_matching": line_matching,
        "lines_after": lines_after,
    }


def _log_alert(
    check: MonitorCheck, critical: bool, timestamp: str, first_line: int
) -> Dict[str, Any]:
    pattern = check.params.get("pattern", "ERROR")
    path = check.params.get("file", "/var/log/syslog")
    if critical:
        details: Dict[str, Any] = {
            "description": f"pattern '{pattern}' matched in {path}",
            "log_pattern": pattern,
            "log_file_path": path,
        }
        details.update(_log_lines(check, first_line, timestamp.replace("T", " ")[:19]))
        return {
            "name": f"Log pattern '{pattern}' found in {path}",
            "level": LEVEL_CRITICAL,
            "timestamp": timestamp,
            "subject": {
                "name": check.name,
                "type": TYPE_LOG,
                "status": "matched",
                "details": details,
            },
        }
    return {
        "name": f"Log pattern '{pattern}' no longer found in {path}",
        "level": LEVEL_OK,
        "timestamp": timestamp,
        "subject": {
            "name": check.name,
            "type": TYPE_LOG,
            "status": "ok",
            "details": {
                "description": f"pattern '{pattern}' expired without new matches",
                "log_pattern": pattern,
                "log_file_path": path,
            },
        },
    }


def _dbus_alert(check: MonitorCheck, critical: bool, timestamp: str) -> Dict[str, Any]:
    watch = check.params.get("watch", "")
    return {
        "name": (
            f"D-Bus signal matched for {check.name}"
            if critical
            else f"D-Bus watch {check.name} quiet"
        ),
        "level": LEVEL_CRITICAL if critical else LEVEL_OK,
        "timestamp": timestamp,
        "subject": {
            "name": check.name,
            "type": TYPE_DBUS,
            "status": "matched" if critical else "ok",
            "details": {"description": f"watch expression: {watch}"},
        },
    }


def build_alert(
    check: MonitorCheck,
    critical: bool,
    timestamp: Optional[str] = None,
    first_line: int = 1,
) -> Dict[str, Any]:
    """Alert payload (``POST /devicemonitor/alert`` item) for a check."""
    stamp = timestamp or _now()
    if check.type == TYPE_SERVICE:
        return _service_alert(check, critical, stamp)
    if check.type == TYPE_LOG:
        return _log_alert(check, critical, stamp, first_line)
    return _dbus_alert(check, critical, stamp)


@dataclass
class Incident:
    """A check in CRITICAL state, counting polls until recovery."""

    check: MonitorCheck
    remaining_polls: int


class MonitorEngine:
    """Per-device state of the Monitor add-on (pure, no I/O).

    ``tick()`` is called once per poll and returns the alerts to send:
    new incidents (CRITICAL) and recoveries (OK).
    """

    def __init__(
        self,
        checks: List[MonitorCheck],
        incident_rate: float = DEFAULT_INCIDENT_RATE,
        recovery_polls: int = DEFAULT_RECOVERY_POLLS,
        scheduled: Optional[Iterable[Dict[str, Any]]] = None,
        rng: Optional[random.Random] = None,
    ):
        self.checks = list(checks)
        self.incident_rate = incident_rate
        self.recovery_polls = max(1, int(recovery_polls))
        self.active: Dict[str, Incident] = {}
        self.polls = 0
        self._next_line = 1
        self._rng = rng or random.Random()
        # Deterministic incidents addressed to this device: {check,
        # after_polls, recovery_polls, remaining}
        self._scheduled: List[Dict[str, Any]] = [
            {
                "check": entry["check"],
                "after_polls": int(entry.get("after_polls", 1)),
                "recovery_polls": entry.get("recovery_polls"),
                "remaining": int(entry.get("times", 1)),
            }
            for entry in (scheduled or [])
        ]

    def config_payload(self) -> List[Dict[str, str]]:
        return [c.as_config() for c in self.checks]

    def _check(self, name: str) -> Optional[MonitorCheck]:
        return next((c for c in self.checks if c.name == name), None)

    def _open(
        self, check: MonitorCheck, recovery_polls: Optional[int]
    ) -> Dict[str, Any]:
        polls = int(recovery_polls) if recovery_polls else self.recovery_polls
        self.active[check.name] = Incident(check, max(1, polls))
        alert = build_alert(check, True, first_line=self._next_line)
        if check.type == TYPE_LOG:
            self._next_line += 6
        return alert

    def open_incident(
        self, check_name: str, recovery_polls: Optional[int] = None
    ) -> Optional[Dict[str, Any]]:
        """Force a check into CRITICAL (used by the scheduled incidents)."""
        check = self._check(check_name)
        if check is None or check_name in self.active:
            return None
        return self._open(check, recovery_polls)

    def tick(self) -> List[Dict[str, Any]]:
        """Advance one poll; return the alerts to send in order."""
        self.polls += 1
        alerts: List[Dict[str, Any]] = []

        # Recoveries first: an incident that reaches 0 sends OK. A check
        # that just recovered stays quiet for the rest of this poll.
        recovered = set()
        for name in list(self.active):
            incident = self.active[name]
            incident.remaining_polls -= 1
            if incident.remaining_polls <= 0:
                del self.active[name]
                recovered.add(name)
                alerts.append(build_alert(incident.check, False))

        # Scheduled incidents (demos): fire at their poll, spend the budget.
        for entry in self._scheduled:
            if entry["remaining"] <= 0 or self.polls < entry["after_polls"]:
                continue
            if entry["check"] in recovered:
                continue
            alert = self.open_incident(entry["check"], entry["recovery_polls"])
            if alert is not None:
                entry["remaining"] -= 1
                entry["after_polls"] = self.polls + self.recovery_polls + 1
                alerts.append(alert)

        # Random incidents on the checks that are quiet.
        if self.incident_rate > 0:
            for check in self.checks:
                if check.name in self.active or check.name in recovered:
                    continue
                if check.type == TYPE_DBUS:
                    continue
                if self._rng.random() < self.incident_rate:
                    alerts.append(self._open(check, None))

        return alerts

    @property
    def status(self) -> str:
        """Overall state, CRITICAL while any incident is open."""
        return LEVEL_CRITICAL if self.active else LEVEL_OK
