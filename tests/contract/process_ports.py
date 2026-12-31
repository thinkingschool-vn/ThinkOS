"""Which TCP ports a process and its descendants listen on, with nothing but what the operating system ships."""
from __future__ import annotations

import os
import re
import subprocess
from pathlib import Path

_TOOL_TIMEOUT_S = 30
_LINUX_LISTEN = "0A"


def listening_ports(root_pid: int) -> set[int]:
    """Ports held by `root_pid` or anything it started, directly or not."""
    windows = os.name == "nt"
    family = _descendants(root_pid, _parents_windows() if windows else _parents_linux())
    return _ports_windows(family) if windows else _ports_linux(family)


def supported() -> bool:
    return os.name == "nt" or Path("/proc/net/tcp").exists()


def _descendants(root_pid: int, parents: dict[int, int]) -> set[int]:
    family, grown = {root_pid}, True
    while grown:
        children = {pid for pid, parent in parents.items() if parent in family} - family
        family, grown = family | children, bool(children)
    return family


def _output(*command: str) -> str:
    return subprocess.run(command, capture_output=True, text=True, errors="replace", timeout=_TOOL_TIMEOUT_S,
                          check=True).stdout


def _parents_windows() -> dict[int, int]:
    script = 'Get-CimInstance Win32_Process | ForEach-Object { "$($_.ProcessId) $($_.ParentProcessId)" }'
    lines = _output("powershell", "-NoProfile", "-NonInteractive", "-Command", script).splitlines()
    return {int(pid): int(parent) for pid, parent in (line.split() for line in lines if line.strip())}


def _ports_windows(pids: set[int]) -> set[int]:
    # The state column is translated on a localised Windows. A listening socket is the one with no remote port.
    rows = re.findall(r"^\s*TCP\s+\S+:(\d+)\s+\S+:0\s+\S+.*?(\d+)\s*$", _output("netstat", "-ano"), re.MULTILINE)
    return {int(port) for port, pid in rows if int(pid) in pids}


def _parents_linux() -> dict[int, int]:
    parents = {}
    for stat in Path("/proc").glob("[0-9]*/stat"):
        try:
            # The command name is in brackets and may hold spaces: the parent is the second field after it.
            parents[int(stat.parent.name)] = int(stat.read_text(errors="replace").rpartition(")")[2].split()[1])
        except (OSError, IndexError, ValueError):   # the process ended in between
            continue
    return parents


def _ports_linux(pids: set[int]) -> set[int]:
    held = set()
    for pid in pids:
        try:
            held |= {os.readlink(link) for link in Path(f"/proc/{pid}/fd").iterdir()}
        except OSError:
            continue
    ports = set()
    for table in ("/proc/net/tcp", "/proc/net/tcp6"):
        rows = Path(table).read_text().splitlines()[1:] if Path(table).exists() else []
        for local, state, inode in ((f[1], f[3], f[9]) for f in map(str.split, rows)):
            if state == _LINUX_LISTEN and f"socket:[{inode}]" in held:
                ports.add(int(local.rpartition(":")[2], 16))
    return ports
