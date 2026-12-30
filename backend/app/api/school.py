"""The AI traders at school (research/ai_school.py): what each version made of $10,000 on past days, read from GitHub for the picture on Home."""
import logging
import time

import httpx

log = logging.getLogger("school")
REPORT = "https://raw.githubusercontent.com/SHIV5125/ai-trading-school/school/report-practice-1.json"
NAMES = {"small": "Like the live one", "learns": "Learns from its past", "careful-small": "Checks what it owns", "careful-large": "Bigger AI, checks what it owns",
         "daily": "Decides once a day", "experienced": "Once a day, with experience", "daily-large": "Bigger AI, once a day", "experienced-large": "Bigger AI, once a day, experience", "words-large": "Does what it says", "all-skills": "All skills in one AI", "all-skills-news": "All skills and news", "rule": "Simple rule, no AI"}
FRESH, RETRY = 600, 300  # seconds
_saved: dict = {"next": 0.0, "value": None}


def points(raw: list) -> list[list[float]]:
    return [[int(at), float(dollars)] for at, dollars in raw]


def read_school() -> dict | None:
    """Only what the dashboard shows, checked, because the file comes from the internet. None before the first day of school."""
    if time.time() < _saved["next"]:
        return _saved["value"]
    try:
        found = httpx.get(REPORT, timeout=8).raise_for_status().json()
        traders = [{"id": key, "name": name, "done": int(t["accounts"]) / int(t.get("of", found["accounts"])), "result": float(t["result"]), "costs": float(t["costs a year"]), "trades": float(t["trades a month"]), "line": points(found["lines"][key])}
                   for key, name in NAMES.items() if (t := found["traders"].get(key))]
        _saved.update(value={"traders": traders, "holding": points(found["lines"]["holding"])}, next=time.time() + FRESH)
    except (httpx.HTTPError, ValueError, KeyError, TypeError, AttributeError) as error:
        log.info("The school's report could not be read: %r", error)
        _saved["next"] = time.time() + RETRY
    return _saved["value"]
