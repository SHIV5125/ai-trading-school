"""Reads what the practice school is doing right now, for the dashboard."""
import json
from datetime import datetime, timezone
from pathlib import Path

from app.training.practice import FOLDER

QUIET_SECONDS = 60  # no news for this long means it is not running
SHOWN = 120


def whole(line: str) -> bool:
    """A power cut can leave half a line behind."""
    return line.startswith("{") and line.endswith("}")


def read_practice(folder: Path = FOLDER) -> dict | None:
    """The group in training with every trader's score, and the latest finished groups. None if it has never run."""
    try:
        now = json.loads((folder / "now.json").read_text(encoding="utf-8"))
    except (FileNotFoundError, PermissionError, ValueError):
        return None
    finished = folder / "finished.jsonl"
    lines = list(filter(whole, finished.read_text(encoding="utf-8").splitlines())) if finished.exists() else []
    age = (datetime.now(timezone.utc) - datetime.fromisoformat(now["updated"])).total_seconds()
    return {**now, "running": age < QUIET_SECONDS, "finished_count": len(lines), "finished": [json.loads(line) for line in lines[-SHOWN:]]}
