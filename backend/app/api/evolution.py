"""Reads the evolving brain's public report from GitHub, so the dashboard can show it."""
import logging
import time

import httpx

from app.training.evolution import LEAST_DAYS, LEAST_TRADES

log = logging.getLogger("evolution")
REPORT = "https://raw.githubusercontent.com/SHIV5125/ai-trading-school/evolution"
FILES = {"Bitcoin and Ethereum": "record.json", "20 coins": "record_20_coins.json"}
FRESH, RETRY = 3600, 300  # seconds before asking again after an answer, and after a failure
_saved: dict = {"next": 0.0, "value": None}


def clean(record: dict) -> dict:
    """Only the numbers the dashboard shows, checked, because the file comes from the internet."""
    return {"days": float(record["days"]), "return": float(record["return"]), "trades": int(record["trades"]),
            "random_as_good": float(record["random_as_good"]), "passed": record["passed"] is True, "brains": len(record["months"])}


def read_report() -> dict | None:
    """The newest report, or the last one that could be read."""
    if time.time() < _saved["next"]:
        return _saved["value"]
    try:
        with httpx.Client(timeout=8) as client:
            answers = {name: client.get(f"{REPORT}/{file}") for name, file in FILES.items()}
        found = {name: a.raise_for_status().json() for name, a in answers.items() if a.status_code != 404}
        if found:
            _saved["value"] = {"updated": str(next(iter(found.values()))["updated"]), "days_needed": LEAST_DAYS, "trades_needed": LEAST_TRADES,
                               "records": [{"name": name, "result": clean(r)} for name, r in found.items()]}
        _saved["next"] = time.time() + FRESH
    except (httpx.HTTPError, ValueError, KeyError, TypeError) as error:
        log.warning("The evolving brain's report could not be read: %r", error)
        _saved["next"] = time.time() + RETRY
    return _saved["value"]
