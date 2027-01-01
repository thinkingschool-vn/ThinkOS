"""Ask a server that harness.py started to stop: SIGTERM, or Ctrl+Break on Windows.

On Windows only a process on the same console can send that, so this file runs itself once more and joins the console of
the server, which has no window."""
from __future__ import annotations

import os
import signal
import subprocess
import sys


def ask_to_stop(pid: int) -> None:
    if os.name != "nt":
        return os.kill(pid, signal.SIGTERM)
    subprocess.run([sys.executable, __file__, str(pid)], check=True, timeout=30, creationflags=subprocess.CREATE_NO_WINDOW)


def _press_ctrl_break(pid: int) -> bool:
    import ctypes
    console = ctypes.windll.kernel32
    console.FreeConsole()
    # The server leads a process group of its own. This process is not in it.
    return bool(console.AttachConsole(pid) and console.GenerateConsoleCtrlEvent(signal.CTRL_BREAK_EVENT, pid))


if __name__ == "__main__":
    sys.exit(0 if _press_ctrl_break(int(sys.argv[1])) else 1)
