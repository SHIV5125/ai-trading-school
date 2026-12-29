"""Starts a part of the system in the background, with its messages in a log file.

Run: pythonw -m app.service worker
     pythonw -m app.service dashboard
"""
import runpy
import sys
from pathlib import Path

PARTS = {"worker": "app.live.worker", "dashboard": "app.api.main"}
LOGS = Path(__file__).parents[2] / "data" / "logs"
LARGEST_LOG = 5_000_000  # bytes


def main() -> None:
    name = sys.argv[1]
    LOGS.mkdir(parents=True, exist_ok=True)
    log = LOGS / f"{name}.log"
    if log.exists() and log.stat().st_size > LARGEST_LOG:
        try:
            log.replace(log.with_suffix(".old.log"))
        except PermissionError:  # Windows: someone is reading it. The next start tries again.
            pass
    # pythonw has no window, so without this every message would be lost.
    sys.stdout = sys.stderr = open(log, "a", encoding="utf-8", buffering=1)
    sys.argv = [name]
    runpy.run_module(PARTS[name], run_name="__main__")


if __name__ == "__main__":
    main()
