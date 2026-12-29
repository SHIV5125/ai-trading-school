"""How far the test on past days is (research/past_days.py), read from GitHub, so the dashboard can show it. Results only exist once all days are judged."""
import logging
import time

import httpx

log = logging.getLogger("past_days")
PROJECT = "SHIV5125/ai-trading-school"
FILES = f"https://api.github.com/repos/{PROJECT}/git/trees/past-days?recursive=1"
RESULT = f"https://raw.githubusercontent.com/{PROJECT}/past-days/result.json"
AIS = {"qwen-4b": "Small AI", "qwen-9b": "Medium AI", "gpt-oss-20b": "Big AI"}
DAYS = 289
FRESH, RETRY = 900, 600  # seconds. GitHub answers only 60 questions an hour
_saved: dict = {"next": 0.0, "value": None}


def verdict(found: dict) -> dict:
    """Only what the dashboard shows, checked, because the file comes from the internet."""
    return {"skill": float(found["skill"]), "passed": found["passed"] is True}


def read_progress() -> dict | None:
    """Answered days of each AI, and the skill once it is judged. The last good answer when GitHub cannot be reached."""
    if time.time() < _saved["next"]:
        return _saved["value"]
    try:
        with httpx.Client(timeout=8) as client:
            paths = [str(f["path"]) for f in client.get(FILES).raise_for_status().json()["tree"]]
            judged = client.get(RESULT).raise_for_status().json() if "result.json" in paths else {}
        rows = [{"name": label, "done": min(DAYS, sum(p.startswith(f"picks/{name}/") and p.endswith(".json") for p in paths)),
                 "day": verdict(judged[name]) if name in judged else None, "week": verdict(judged[name]["week"]) if name in judged else None}
                for name, label in AIS.items()]
        _saved.update(value={"days": DAYS, "ais": rows}, next=time.time() + FRESH)
    except (httpx.HTTPError, ValueError, KeyError, TypeError, AttributeError) as error:
        log.warning("The test on past days could not be read: %r", error)
        _saved["next"] = time.time() + RETRY
    return _saved["value"]
