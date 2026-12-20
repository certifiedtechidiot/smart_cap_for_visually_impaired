"""Thread-safe timestamped logging helpers for SmartCap."""

from __future__ import annotations

import threading
from datetime import datetime

_LOG_LOCK = threading.Lock()


def timestamp() -> str:
    """Return a filesystem-safe timestamp string."""
    return datetime.now().strftime("%Y%m%d_%H%M%S")


def log(message: str) -> None:
    """Print a timestamped log line atomically."""
    now = datetime.now().strftime("%H:%M:%S")
    with _LOG_LOCK:
        print(f"[{now}] {message}", flush=True)
