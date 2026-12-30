"""What works right now on GitHub's free computers, in plain words, so that nobody has to ask."""
import logging
import time
from datetime import datetime

import httpx

log = logging.getLogger("work")
RUNS = "https://api.github.com/repos/SHIV5125/ai-trading-school/actions/runs"
JOBS = {"AI traders": ("robot", "Live traders decide"), "AI school": ("learn", "AI traders at school"), "Past days": ("clock", "Three AIs answer past days"),
        "Daily contest": ("coins", "Daily contest of the AIs"), "Evolving brain": ("allround", "The brain evolves"), "Public strategies": ("trend", "449 public strategies"),
        "Headlines": ("news", "Collects old headlines"), "Training experiments": ("allround", "Trains new brains")}
TESTS = {"form_test": "Teaches traders to say why", "words_test": "Do traders do what they say?", "think_test": "How fast can an AI think?"}
HIDDEN = ("Check", "Clock")  # housekeeping, over in a moment
FRESH, OLD = 600, 1800  # seconds. GitHub answers only 60 questions an hour
_saved: dict = {"next": 0.0, "value": [], "read": 0.0}


def job(run: dict) -> dict | None:
    """Only known names are shown: the list comes from the internet."""
    name, branch = str(run["name"]), str(run["head_branch"])
    if name in HIDDEN:
        return None
    glyph, title = JOBS.get(name, ("prices", TESTS.get(branch.removeprefix("research/"), "Tests an idea")))
    return {"id": int(run["id"]), "glyph": glyph, "title": title, "since": datetime.fromisoformat(run["run_started_at"]).isoformat(),
            "in_line": run["status"] == "queued"}  # nothing of it runs yet


def read_work() -> list[dict]:
    """The jobs at work, longest first, then those that wait. The last good answer when GitHub cannot be reached, for half an hour."""
    if time.time() >= _saved["next"]:
        try:
            with httpx.Client(timeout=8) as client:
                runs = [r for s in ("in_progress", "queued") for r in client.get(RUNS, params={"status": s, "per_page": 30}).raise_for_status().json()["workflow_runs"]]
            _saved.update(value=sorted(filter(None, map(job, runs)), key=lambda j: (j["in_line"], j["since"])), next=time.time() + FRESH, read=time.time())
        except (httpx.HTTPError, ValueError, KeyError, TypeError, AttributeError) as error:
            log.warning("The jobs on GitHub could not be read: %r", error)
            _saved["next"] = time.time() + FRESH
    return _saved["value"] if time.time() - _saved["read"] < OLD else []
