"""Fake shell of a simulated device (Troubleshoot add-on).

mender-connect spawns a real ``/bin/sh`` on a pty and relays raw bytes;
here the "pty" is a fixed command interpreter: it echoes keystrokes,
handles Enter / Backspace / Ctrl-C / Ctrl-D / Ctrl-L and answers a known
set of commands with data from the device's inventory and virtual
filesystem. Nothing is ever executed on the host.
"""

import random
import shlex
import time
from datetime import datetime, timezone
from typing import Callable, Dict, List, Optional

from .. import __version__
from .vfs import VirtualFS

CRLF = "\r\n"

#: Commands shown by ``help``.
HELP = [
    "help                      this list",
    "ls [-l] [path]            list files (virtual filesystem)",
    "cat|head|tail <file>      print a file",
    "grep <pattern> <file>     search a file",
    "cd <dir> | pwd            change / print directory",
    "uname -a | hostname       kernel and host",
    "uptime | date | whoami    system basics",
    "df -h | free -m | ip a    disk, memory, interfaces",
    "ps | env                  processes, environment",
    "systemctl status <unit>   service status",
    "journalctl -u <unit> [-n N]",
    "mender-update show-artifact | show-provides | check-update | send-inventory",
    "mender-orchestrator show  components of a System device",
    "clear | exit              clear the screen / end the session",
]


class FakeShell:
    """Line-oriented interpreter with terminal echo semantics.

    ``feed(data)`` takes the bytes typed in the terminal and returns the bytes
    to print; ``exited`` becomes True after ``exit`` or Ctrl-D.
    """

    def __init__(
        self,
        hostname: str,
        inventory: Dict[str, object],
        fs: VirtualFS,
        components: Optional[Dict[str, Dict[str, object]]] = None,
        on_check_update: Optional[Callable[[], None]] = None,
        on_send_inventory: Optional[Callable[[], None]] = None,
        user: str = "root",
        started_at: Optional[float] = None,
    ):
        self.hostname = hostname
        self.inventory = inventory
        self.fs = fs
        self.components = components or {}
        self.on_check_update = on_check_update
        self.on_send_inventory = on_send_inventory
        self.user = user
        self.cwd = "/root"
        self.exited = False
        self.width = 80
        self.height = 24
        self._line = ""
        self._escape = ""
        self._started = started_at if started_at is not None else time.time()
        self._history: List[str] = []

    # ------------------------------------------------------------ terminal
    @property
    def prompt(self) -> str:
        cwd = "~" if self.cwd == "/root" else self.cwd
        return f"{self.user}@{self.hostname}:{cwd}# "

    def banner(self) -> bytes:
        kernel = self.inventory.get("kernel_version", "5.15.0")
        lines = [
            f"Welcome to {self.hostname} (Linux {kernel}) - Mender Fleet Simulator "
            f"{__version__}",
            "This is a simulated terminal: type 'help' for the supported commands.",
            "",
        ]
        return (CRLF.join(lines) + self.prompt).encode("utf-8")

    def resize(self, width: int, height: int) -> None:
        if width > 0 and height > 0:
            self.width, self.height = int(width), int(height)

    def feed(self, data: bytes) -> bytes:
        """Process terminal input; return what the terminal must display."""
        out: List[str] = []
        for ch in data.decode("utf-8", errors="replace"):
            if self._escape:
                # Inside an escape sequence (arrows, function keys): swallow it.
                self._escape += ch
                if ch.isalpha() or ch == "~":
                    self._escape = ""
                continue
            if ch == "\x1b":
                self._escape = ch
            elif ch in ("\r", "\n"):
                out.append(CRLF)
                out.append(self._run_line(self._line))
                self._line = ""
                if self.exited:
                    break
                out.append(self.prompt)
            elif ch in ("\x7f", "\x08"):
                if self._line:
                    self._line = self._line[:-1]
                    out.append("\b \b")
            elif ch == "\x03":  # Ctrl-C
                self._line = ""
                out.append("^C" + CRLF + self.prompt)
            elif ch == "\x04":  # Ctrl-D
                if not self._line:
                    out.append("logout" + CRLF)
                    self.exited = True
                    break
            elif ch == "\x0c":  # Ctrl-L
                out.append("\x1b[2J\x1b[H" + self.prompt + self._line)
            elif ch == "\x15":  # Ctrl-U
                out.append("\b \b" * len(self._line))
                self._line = ""
            elif ch == "\t":
                continue
            elif ch.isprintable():
                self._line += ch
                out.append(ch)
        return "".join(out).encode("utf-8")

    # ------------------------------------------------------------ commands
    def run(self, line: str) -> str:
        """Run one command line and return its output (CRLF terminated)."""
        return self._run_line(line)

    def _run_line(self, line: str) -> str:
        line = line.strip()
        if not line:
            return ""
        self._history.append(line)
        try:
            argv = shlex.split(line)
        except ValueError as e:
            return f"-sh: syntax error: {e}{CRLF}"
        if not argv:
            return ""
        cmd, args = argv[0], argv[1:]
        handler = getattr(self, f"_cmd_{cmd.replace('-', '_')}", None)
        if handler is None:
            return f"-sh: {cmd}: not found{CRLF}"
        try:
            result = handler(args)
        except (FileNotFoundError, IsADirectoryError, NotADirectoryError) as e:
            kind = {
                FileNotFoundError: "No such file or directory",
                IsADirectoryError: "Is a directory",
                NotADirectoryError: "Not a directory",
            }[type(e)]
            return f"{cmd}: {e}: {kind}{CRLF}"
        except ValueError as e:
            return f"{cmd}: invalid argument: {e}{CRLF}"
        except Exception as e:  # never let a typo reach the websocket loop
            return f"{cmd}: error: {type(e).__name__}: {e}{CRLF}"
        return result

    def _lines(self, lines: List[str]) -> str:
        return "".join(line + CRLF for line in lines)

    def _path(self, arg: str) -> str:
        return self.fs.normalize(arg, self.cwd)

    # -- basics
    def _cmd_help(self, args: List[str]) -> str:
        return self._lines(
            ["Simulated shell - supported commands:"] + ["  " + h for h in HELP]
        )

    def _cmd_exit(self, args: List[str]) -> str:
        self.exited = True
        return "logout" + CRLF

    _cmd_logout = _cmd_exit

    def _cmd_clear(self, args: List[str]) -> str:
        return "\x1b[2J\x1b[H"

    def _cmd_echo(self, args: List[str]) -> str:
        return " ".join(args) + CRLF

    def _cmd_true(self, args: List[str]) -> str:
        return ""

    def _cmd_pwd(self, args: List[str]) -> str:
        return self.cwd + CRLF

    def _cmd_cd(self, args: List[str]) -> str:
        target = self._path(args[0] if args else "~")
        if not self.fs.exists(target):
            return (
                f"-sh: cd: {args[0] if args else '~'}: No such file or directory{CRLF}"
            )
        if not self.fs.is_dir(target):
            return f"-sh: cd: {args[0]}: Not a directory{CRLF}"
        self.cwd = target
        return ""

    def _cmd_whoami(self, args: List[str]) -> str:
        return self.user + CRLF

    def _cmd_id(self, args: List[str]) -> str:
        return f"uid=0({self.user}) gid=0(root) groups=0(root){CRLF}"

    def _cmd_hostname(self, args: List[str]) -> str:
        return self.hostname + CRLF

    def _cmd_date(self, args: List[str]) -> str:
        return datetime.now(timezone.utc).strftime("%a %b %d %H:%M:%S UTC %Y") + CRLF

    def _cmd_uname(self, args: List[str]) -> str:
        kernel = self.inventory.get("kernel_version", "5.15.0")
        arch = self.inventory.get("cpu_arch", "aarch64")
        if "-a" in args or "--all" in args:
            return (
                f"Linux {self.hostname} {kernel} #1 SMP PREEMPT {arch} GNU/Linux{CRLF}"
            )
        if "-r" in args:
            return f"{kernel}{CRLF}"
        if "-m" in args:
            return f"{arch}{CRLF}"
        return "Linux" + CRLF

    def _cmd_uptime(self, args: List[str]) -> str:
        secs = int(time.time() - self._started)
        days, rem = divmod(secs, 86400)
        hours, rem = divmod(rem, 3600)
        mins = rem // 60
        now = datetime.now(timezone.utc).strftime("%H:%M:%S")
        up = f"{days} days, {hours:02d}:{mins:02d}" if days else f"{hours}:{mins:02d}"
        return f" {now} up {up},  1 user,  load average: 0.08, 0.12, 0.10{CRLF}"

    def _cmd_env(self, args: List[str]) -> str:
        return self._lines(
            [
                (
                    f"HOME=/{self.user}"
                    if self.user == "root"
                    else f"HOME=/home/{self.user}"
                ),
                f"USER={self.user}",
                "TERM=xterm-256color",
                "PATH=/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin",
                "SHELL=/bin/sh",
                f"MENDER_DEVICE_TYPE={self.inventory.get('device_type', 'unknown')}",
            ]
        )

    def _cmd_ps(self, args: List[str]) -> str:
        rows = [
            ("1", "root", "/sbin/init"),
            ("212", "root", "/usr/bin/mender-updated --log-level info"),
            ("213", "root", "/usr/bin/mender-authd"),
            ("298", "root", "/usr/bin/mender-connect daemon"),
            ("301", "root", "/usr/bin/mender-monitor"),
            ("412", "root", "/bin/sh"),
        ]
        return self._lines(
            ["  PID USER     COMMAND"] + [f"{p:>5} {u:<8} {c}" for p, u, c in rows]
        )

    def _cmd_df(self, args: List[str]) -> str:
        return self._lines(
            [
                "Filesystem      Size  Used Avail Use% Mounted on",
                "/dev/mmcblk0p2  1.9G  1.1G  703M  61% /",
                "/dev/mmcblk0p4  5.7G  312M  5.1G   6% /data",
                "tmpfs           1.9G  8.0K  1.9G   1% /tmp",
            ]
        )

    def _cmd_free(self, args: List[str]) -> str:
        total = (
            int(self.inventory.get("mem_total_kB", 1024 * 1024) or 1024 * 1024) // 1024
        )
        used = total * 2 // 5
        return self._lines(
            [
                "              total        used        free      shared  buff/cache"
                "   available",
                f"Mem:      {total:>9} {used:>11} {total - used - 64:>11} {8:>11} "
                f"{64:>11} {total - used:>11}",
                f"Swap:     {0:>9} {0:>11} {0:>11}",
            ]
        )

    def _cmd_ip(self, args: List[str]) -> str:
        mac = str(
            self.inventory.get(
                "host_mac", self.inventory.get("mac", "02:00:00:00:00:01")
            )
        )
        return self._lines(
            [
                "1: lo: <LOOPBACK,UP,LOWER_UP> mtu 65536 state UNKNOWN",
                "    inet 127.0.0.1/8 scope host lo",
                "2: eth0: <BROADCAST,MULTICAST,UP,LOWER_UP> mtu 1500 state UP",
                f"    link/ether {mac} brd ff:ff:ff:ff:ff:ff",
                "    inet 192.168.1.42/24 brd 192.168.1.255 scope global dynamic eth0",
            ]
        )

    # -- files
    def _cmd_ls(self, args: List[str]) -> str:
        long = "-l" in args or "-la" in args or "-al" in args
        targets = [a for a in args if not a.startswith("-")] or ["."]
        out: List[str] = []
        for t in targets:
            path = self._path(t)
            if not self.fs.exists(path):
                raise FileNotFoundError(t)
            if self.fs.is_dir(path):
                names = self.fs.listdir(path)
                if len(targets) > 1:
                    out.append(f"{t}:")
            else:
                names = [path.rsplit("/", 1)[-1]]
                path = path.rsplit("/", 1)[0] or "/"
            if long:
                for name in names:
                    node = self.fs.get(f"{path.rstrip('/')}/{name}")
                    if node is None:
                        continue
                    kind = "d" if node.is_dir else "-"
                    perm = "rwxr-xr-x" if node.is_dir else self._perm(node.mode)
                    stamp = datetime.fromtimestamp(node.mtime, timezone.utc).strftime(
                        "%b %d %H:%M"
                    )
                    out.append(
                        f"{kind}{perm} 1 root root {node.size:>8} {stamp} {name}"
                    )
            else:
                out.append("  ".join(names))
        return self._lines([o for o in out if o != ""]) if out else ""

    @staticmethod
    def _perm(mode: int) -> str:
        bits = "rwxrwxrwx"
        return "".join(b if mode & (1 << (8 - i)) else "-" for i, b in enumerate(bits))

    def _read(self, arg: str) -> List[str]:
        path = self._path(arg)
        return self.fs.read(path).decode("utf-8", errors="replace").splitlines()

    def _cmd_cat(self, args: List[str]) -> str:
        if not args:
            return ""
        return self._lines([line for a in args for line in self._read(a)])

    def _cmd_head(self, args: List[str]) -> str:
        n, files = self._n_and_files(args, 10)
        return self._lines([line for f in files for line in self._read(f)[:n]])

    def _cmd_tail(self, args: List[str]) -> str:
        n, files = self._n_and_files(args, 10)
        return self._lines([line for f in files for line in self._read(f)[-n:]])

    @staticmethod
    def _count(value: object, default: int) -> int:
        try:
            n = int(str(value))
        except (TypeError, ValueError):
            raise ValueError(f"invalid number of lines: '{value}'")
        return max(0, n) if n else default

    @classmethod
    def _n_and_files(cls, args: List[str], default: int):
        n = default
        files: List[str] = []
        it = iter(args)
        for a in it:
            if a == "-n":
                n = cls._count(next(it, default), default)
            elif a.startswith("-n"):
                n = cls._count(a[2:], default)
            elif a.startswith("-") and a[1:].isdigit():
                n = cls._count(a[1:], default)
            else:
                files.append(a)
        return n, files

    def _cmd_grep(self, args: List[str]) -> str:
        flags = [a for a in args if a.startswith("-")]
        rest = [a for a in args if not a.startswith("-")]
        if len(rest) < 2:
            return f"usage: grep [-i] <pattern> <file>{CRLF}"
        pattern, files = rest[0], rest[1:]
        fold = "-i" in flags
        hits = []
        for f in files:
            for line in self._read(f):
                hay = line.lower() if fold else line
                if (pattern.lower() if fold else pattern) in hay:
                    hits.append(f"{f}:{line}" if len(files) > 1 else line)
        return self._lines(hits)

    # -- services
    _UNITS = (
        "mender-updated",
        "mender-authd",
        "mender-connect",
        "mender-monitor",
        "systemd-journald",
        "sshd",
    )

    def _cmd_systemctl(self, args: List[str]) -> str:
        if len(args) >= 2 and args[0] == "status":
            unit = args[1].replace(".service", "")
            if unit not in self._UNITS:
                return f"Unit {unit}.service could not be found.{CRLF}"
            return self._lines(
                [
                    f"● {unit}.service - {unit}",
                    f"     Loaded: loaded (/lib/systemd/system/{unit}.service; "
                    "enabled)",
                    "     Active: active (running) since boot",
                    f"   Main PID: {random.randint(200, 900)} ({unit})",
                ]
            )
        if args and args[0] in ("list-units", "list"):
            return self._lines(
                [f"{u}.service loaded active running" for u in self._UNITS]
            )
        return f"usage: systemctl status <unit>{CRLF}"

    def _cmd_journalctl(self, args: List[str]) -> str:
        unit = "mender-updated"
        n = 10
        it = iter(args)
        for a in it:
            if a == "-u":
                unit = next(it, unit).replace(".service", "")
            elif a == "-n":
                n = self._count(next(it, n), n)
            elif a.startswith("-n"):
                n = self._count(a[2:], n)
        stamp = datetime.now(timezone.utc).strftime("%b %d %H:%M:%S")
        tag = f"{stamp} {self.hostname}"
        artifact = self.inventory.get("artifact_name", "unknown")
        entries = {
            "mender-updated": [
                f"{tag} mender-updated[212]: Installed artifact: {artifact}",
                f"{tag} mender-updated[212]: State transition: idle -> check-wait",
                f"{tag} mender-updated[212]: No update available",
                f"{tag} mender-updated[212]: Inventory sent",
            ],
            "mender-connect": [
                f"{tag} mender-connect[298]: connected to the Mender server",
                f"{tag} mender-connect[298]: session: accepting new session",
                f"{tag} mender-connect[298]: starting shell session",
            ],
        }
        lines = entries.get(unit, [f"{tag} {unit}[1]: started"])
        return self._lines(["-- Journal begins at boot --"] + (lines * 3)[-n:])

    # -- mender
    def _cmd_mender_update(self, args: List[str]) -> str:
        sub = args[0] if args else ""
        if sub == "show-artifact":
            return str(self.inventory.get("artifact_name", "unknown")) + CRLF
        if sub == "show-provides":
            keys = [
                k
                for k in sorted(self.inventory)
                if k in ("artifact_name", "device_type")
                or k.startswith(("rootfs-image.", "data-partition."))
            ]
            return self._lines([f"{k}={self.inventory[k]}" for k in keys])
        if sub == "check-update":
            if self.on_check_update:
                self.on_check_update()
            return "Forcing update check" + CRLF
        if sub == "send-inventory":
            if self.on_send_inventory:
                self.on_send_inventory()
            return "Forcing inventory update" + CRLF
        if sub in ("--version", "version"):
            return f"mender-update {__version__} (simulated){CRLF}"
        return self._lines(
            [
                "Usage: mender-update "
                "[show-artifact|show-provides|check-update|send-inventory]"
            ]
        )

    _cmd_mender = _cmd_mender_update

    def _cmd_mender_orchestrator(self, args: List[str]) -> str:
        if not self.components:
            return (
                "mender-orchestrator: this device is not a System (no components)"
                + CRLF
            )
        sub = args[0] if args else "show"
        if sub in ("show", "list-components", "list"):
            rows = [f"{'COMPONENT':<24} {'TYPE':<24} VERSION"]
            for cid, comp in self.components.items():
                rows.append(
                    f"{cid:<24} {str(comp.get('component_type', '')):<24} "
                    f"{comp.get('version', '')}"
                )
            rows.append("")
            rows.append(
                f"installed manifest: {self.inventory.get('artifact_name', '')}"
            )
            return self._lines(rows)
        return f"Usage: mender-orchestrator show{CRLF}"
