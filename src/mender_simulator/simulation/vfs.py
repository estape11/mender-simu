"""Virtual filesystem of a simulated device (Troubleshoot add-on).

Backs the fake shell (``ls``, ``cat``, …) and the file transfer protocol
(``stat`` / ``get_file`` / ``put_file``). Everything is generated from the
device's inventory and the simulator config; nothing touches the host
filesystem, and the tenant token never appears in any file.
"""

import json
import stat as statmod
import time
from dataclasses import dataclass, field
from typing import Dict, Iterable, List, Optional

from .. import __version__

S_IFREG = statmod.S_IFREG
S_IFDIR = statmod.S_IFDIR


@dataclass
class VNode:
    """A file (``data``) or a directory (``data is None``)."""

    data: Optional[bytes] = None
    mode: int = 0o644
    mtime: float = field(default_factory=time.time)

    @property
    def is_dir(self) -> bool:
        return self.data is None

    @property
    def size(self) -> int:
        return 0 if self.data is None else len(self.data)

    @property
    def st_mode(self) -> int:
        return (S_IFDIR | 0o755) if self.is_dir else (S_IFREG | self.mode)


class VirtualFS:
    """Absolute paths only; parents are created on write."""

    def __init__(self) -> None:
        self._nodes: Dict[str, VNode] = {"/": VNode()}

    # --------------------------------------------------------------- paths
    @staticmethod
    def normalize(path: str, cwd: str = "/") -> str:
        """Resolve ``path`` against ``cwd`` (``~`` = ``/root``) to an absolute path."""
        if path in ("", "~"):
            path = "/root"
        elif path.startswith("~/"):
            path = "/root/" + path[2:]
        if not path.startswith("/"):
            path = cwd.rstrip("/") + "/" + path
        parts: List[str] = []
        for part in path.split("/"):
            if part in ("", "."):
                continue
            if part == "..":
                if parts:
                    parts.pop()
                continue
            parts.append(part)
        return "/" + "/".join(parts)

    def _mkdirs(self, path: str) -> None:
        parts = path.strip("/").split("/")
        current = ""
        for part in parts:
            current += "/" + part
            node = self._nodes.get(current)
            if node is None:
                self._nodes[current] = VNode()
            elif not node.is_dir:
                raise NotADirectoryError(current)

    # --------------------------------------------------------------- queries
    def exists(self, path: str) -> bool:
        return path in self._nodes

    def get(self, path: str) -> Optional[VNode]:
        return self._nodes.get(path)

    def is_dir(self, path: str) -> bool:
        node = self._nodes.get(path)
        return node is not None and node.is_dir

    def read(self, path: str) -> bytes:
        node = self._nodes.get(path)
        if node is None:
            raise FileNotFoundError(path)
        if node.is_dir:
            raise IsADirectoryError(path)
        return node.data or b""

    def listdir(self, path: str) -> List[str]:
        node = self._nodes.get(path)
        if node is None:
            raise FileNotFoundError(path)
        if not node.is_dir:
            raise NotADirectoryError(path)
        prefix = path.rstrip("/") + "/"
        names = {
            p[len(prefix) :].split("/", 1)[0]
            for p in self._nodes
            if p.startswith(prefix) and p != path
        }
        return sorted(names)

    # --------------------------------------------------------------- writes
    def write(self, path: str, data: bytes, mode: int = 0o644) -> None:
        parent = path.rsplit("/", 1)[0] or "/"
        if parent != "/":
            self._mkdirs(parent)
        node = self._nodes.get(path)
        if node is not None and node.is_dir:
            raise IsADirectoryError(path)
        self._nodes[path] = VNode(data=data, mode=mode & 0o777, mtime=time.time())

    def mkdir(self, path: str) -> None:
        self._mkdirs(path)

    def remove(self, path: str) -> None:
        node = self._nodes.get(path)
        if node is None:
            raise FileNotFoundError(path)
        if node.is_dir and self.listdir(path):
            raise OSError(f"{path}: directory not empty")
        del self._nodes[path]

    def paths(self) -> Iterable[str]:
        return sorted(self._nodes)


# ------------------------------------------------------------------------- #
# Device image                                                              #
# ------------------------------------------------------------------------- #
def _text(lines: Iterable[str]) -> bytes:
    return ("\n".join(lines) + "\n").encode("utf-8")


def build_device_fs(
    hostname: str,
    inventory: Dict[str, object],
    server_url: str,
    components: Optional[Dict[str, Dict[str, object]]] = None,
    config_data: Optional[Dict[str, str]] = None,
    monitor_checks: Optional[List[Dict[str, str]]] = None,
    identity: Optional[Dict[str, str]] = None,
) -> VirtualFS:
    """The files a Mender device is expected to have, from its inventory."""
    fs = VirtualFS()
    device_type = str(inventory.get("device_type", "unknown"))
    artifact = str(inventory.get("artifact_name", "unknown"))
    kernel = str(inventory.get("kernel_version", "5.15.0"))
    os_name = str(inventory.get("os", inventory.get("os_build", "Mender Linux 1.0")))
    rootfs = str(inventory.get("rootfs-image.version", artifact))
    cpu = str(inventory.get("cpu_model", "ARMv8 Processor rev 3 (v8l)"))

    for d in (
        "/root",
        "/tmp",
        "/data",
        "/etc/mender",
        "/var/lib/mender",
        "/var/log",
        "/usr/share/mender/modules/v3",
        "/proc",
    ):
        fs.mkdir(d)

    fs.write("/etc/hostname", _text([hostname]))
    fs.write(
        "/etc/os-release",
        _text(
            [
                f'NAME="{os_name}"',
                f'VERSION="{rootfs}"',
                f"ID={os_name.split()[0].lower()}",
                f'PRETTY_NAME="{os_name} ({rootfs})"',
                f'VERSION_ID="{rootfs}"',
            ]
        ),
    )
    fs.write(
        "/etc/mender/mender.conf",
        _text(
            [
                "{",
                f'  "ServerURL": "{server_url}",',
                '  "TenantToken": "<redacted by mender-simulator>",',
                '  "UpdatePollIntervalSeconds": 1800,',
                '  "InventoryPollIntervalSeconds": 28800,',
                '  "RetryPollIntervalSeconds": 300,',
                "}",
            ]
        ),
    )
    fs.write(
        "/etc/mender/mender-connect.conf",
        _text(
            [
                "{",
                '  "ShellCommand": "/bin/sh",',
                '  "User": "root",',
                '  "Terminal": {"Width": 80, "Height": 24},',
                '  "Sessions": {"StopExpired": true, "ExpireAfter": 1800,',
                '               "MaxPerUser": 1},',
                '  "FileTransfer": {"Enabled": true}',
                "}",
            ]
        ),
    )
    fs.write("/var/lib/mender/device_type", _text([f"device_type={device_type}"]))
    fs.write("/etc/mender/artifact_info", _text([f"artifact_name={artifact}"]))
    fs.write(
        "/var/lib/mender/provides",
        _text(
            [
                f"{k}={v}"
                for k, v in sorted(inventory.items())
                if k == "artifact_name"
                or k.startswith(("rootfs-image.", "data-partition."))
            ]
        ),
    )
    for module in ("rootfs-image", "single-file", "directory"):
        fs.write(
            f"/usr/share/mender/modules/v3/{module}",
            b"#!/bin/sh\n# update module\n",
            0o755,
        )
    fs.write(
        "/proc/cpuinfo",
        _text(
            [
                "processor\t: 0",
                f"model name\t: {cpu}",
                "BogoMIPS\t: 108.00",
                "",
                "processor\t: 1",
                f"model name\t: {cpu}",
                "BogoMIPS\t: 108.00",
            ]
        ),
    )
    mem_kb = int(inventory.get("mem_total_kB", 1024 * 1024) or 1024 * 1024)
    fs.write(
        "/proc/meminfo",
        _text(
            [
                f"MemTotal:       {mem_kb:>8} kB",
                f"MemFree:        {mem_kb * 2 // 5:>8} kB",
                f"MemAvailable:   {mem_kb * 3 // 5:>8} kB",
            ]
        ),
    )
    fs.write(
        "/proc/version",
        _text([f"Linux version {kernel} (mender-simulator {__version__})"]),
    )
    fs.write(
        "/var/log/mender-updated.log",
        _text(
            [
                f'time="now" level=info msg="Mender client {__version__} started"',
                f'time="now" level=info msg="Installed artifact: {artifact}"',
                f'time="now" level=info msg="Device type: {device_type}"',
                'time="now" level=info msg="State transition: idle -> check-wait"',
            ]
        ),
    )
    if identity:
        fs.write(
            "/var/lib/mender/identity.json", _text([json.dumps(identity, indent=2)])
        )
    if components:
        fs.mkdir("/data/mender-orchestrator")
        for cid, comp in components.items():
            fs.write(
                f"/data/mender-orchestrator/components/{cid}.json",
                _text([json.dumps(comp, indent=2, default=str)]),
            )
    if config_data is not None:
        fs.write(
            "/var/lib/mender-configure/device-config.json",
            _text([json.dumps(config_data, indent=2)]),
            0o600,
        )
    if monitor_checks:
        for check in monitor_checks:
            fs.write(
                "/etc/mender-monitor/monitor.d/available/"
                f"{check['type']}_{check['name']}.sh",
                _text(
                    [
                        "# generated by mender-monitorctl",
                        f'SERVICE_NAME="{check["name"]}"',
                        f'SUBSYSTEM="{check["type"]}"',
                    ]
                ),
                0o755,
            )
    return fs
