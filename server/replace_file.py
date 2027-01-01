"""os.replace for files that other programs read. Windows refuses to replace a file while anybody has it open: a virus
scanner, a backup, an editor. They let go within moments, so it is tried for about a second."""
from __future__ import annotations

import os
import time

_PAUSES_S = (0.005, 0.01, 0.02, 0.05, 0.1, 0.2, 0.3, 0.4)


def replace(source, target) -> None:
    for pause in _PAUSES_S:
        try:
            return os.replace(source, target)
        except PermissionError:
            time.sleep(pause)
    os.replace(source, target)
