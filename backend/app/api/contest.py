"""Reads the scores of the daily AI contest from GitHub, so the dashboard can show them."""
import logging
import time

import httpx

from app.analyst.contest import CONTESTANTS, SIMPLE, summary

log = logging.getLogger("contest")
SCORES = "https://raw.githubusercontent.com/SHIV5125/ai-trading-school/contest/scores.json"
FRESH, RETRY = 3600, 300  # seconds before asking again after an answer, and after a failure
_saved: dict = {"next": 0.0, "value": None}


def clean(scores: dict) -> dict:
    """Only known names and numbers, because the file comes from the internet."""
    return {str(date): {name: {"skill": float(day[name]["skill"]), "profit": float(day[name]["profit"])} for name in (*CONTESTANTS, *SIMPLE) if name in day}
            for date, day in scores.items()}


def read_contest() -> dict:
    """The newest standings, or the last ones that could be read. Zero days before the first score."""
    if time.time() >= _saved["next"]:
        try:
            with httpx.Client(timeout=8) as client:
                answer = client.get(SCORES)
            scores = {} if answer.status_code == 404 else clean(answer.raise_for_status().json())
            _saved["value"] = {**summary(scores), "newest": max(scores, default=None)}
            _saved["next"] = time.time() + FRESH
        except (httpx.HTTPError, ValueError, KeyError, TypeError, AttributeError) as error:
            log.warning("The contest could not be read: %r", error)
            _saved["next"] = time.time() + RETRY
    return _saved["value"] or summary({})
