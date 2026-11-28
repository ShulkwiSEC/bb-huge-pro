"""Machine-load guard for scans. Everything here is cheap and stdlib-only.

The rule the scanner lives by: a scan may be slow, the portal and the machine may not be. Limits (env, all optional):
  BB_SCAN_HEAVY        heavy tools (Chromium/amass/nuclei/katana/...) at once, across all runs   (default 2)
  BB_SCAN_LOAD         start nothing new above this 1-min load per core  (default 0.7)
  BB_SCAN_MIN_MEM_GB   start nothing new below this much free RAM        (default 2)
"""

from __future__ import annotations

import os
import time
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
INSTANCE = Path(os.environ["BB_QUEUE_DIR"]) if os.environ.get("BB_QUEUE_DIR") else REPO_ROOT / "instance"  # lock, logs, tool slots


def cores() -> int:
    return os.cpu_count() or 2


def heavy_slots() -> int:
    return max(0, int(os.environ.get("BB_SCAN_HEAVY", "2")))


def mem_available_gb() -> float:
    try:
        for line in Path("/proc/meminfo").read_text().splitlines():
            if line.startswith("MemAvailable:"):
                return int(line.split()[1]) / 1024 / 1024
    except (OSError, ValueError, IndexError):
        pass
    return 99.0  # unknown platform: do not block on a number we cannot read


def headroom_ok() -> bool:
    load_ok = os.getloadavg()[0] < cores() * float(os.environ.get("BB_SCAN_LOAD", "0.7"))
    return load_ok and mem_available_gb() >= float(os.environ.get("BB_SCAN_MIN_MEM_GB", "2"))


def wait_for_headroom(max_wait: float = 300, step: float = 5, stop=None) -> bool:
    """Block (politely) until the machine has room; gives up after `max_wait` so a permanently busy box cannot starve a scan.

    `stop` (optional) is called every second and may raise to abort the wait (the pipeline's kill/pause check)."""
    deadline = time.monotonic() + max_wait
    while not headroom_ok():
        if time.monotonic() >= deadline:
            return False
        for _ in range(max(1, int(step))):
            if stop:
                stop()
            time.sleep(1)
    return True
