"""Do the jobs on GitHub still run? A failed run there tells nobody, so the age of their newest result does."""
from datetime import datetime, timedelta

from app.api import contest, evolution

MONTHLY, DAILY = timedelta(days=34), timedelta(days=4)  # a contest day is scored a day later, and one lost day is no alarm


def problem(now: datetime) -> str:
    """Empty when all is well or nothing is known yet. Asks nobody: it uses what the dashboard fetched last."""
    found = []
    report, standings = evolution._saved["value"], contest._saved["value"]
    if report and now - datetime.fromisoformat(report["updated"]) > MONTHLY:
        found.append("the evolving brain was not graded this month")
    if standings and standings.get("newest") and now.date() - datetime.fromisoformat(standings["newest"]).date() > DAILY:
        found.append("the daily contest has no new scores")
    return f"{' and '.join(found)}. See github.com, Actions." if found else ""
