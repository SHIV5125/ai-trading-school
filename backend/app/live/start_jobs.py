"""Starts a job on GitHub when GitHub's own timer did not. On 30 December 2026 no timer of this project had ever fired.

Whenever this PC is on, it looks shortly after a timer should have fired. If the result is missing, it pushes `main` to a branch start/JOB,
and that starts the job there (.github/workflows). The job removes the branch and stops at once when the result has arrived meanwhile.
The second timer there (clock.yml) starts itself again after every run. Once an hour this looks whether that chain still lives.
"""
import asyncio
import logging
import subprocess
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path

import httpx

from app.analyst import cloud
from app.live.hire import forming_candle

log = logging.getLogger("jobs")
FOLDER = cloud.DATA / "start-jobs"  # an own copy, so nothing here can disturb the one the trading loop uses
CHECK_SECONDS = 60
ROUND = (timedelta(minutes=8), timedelta(minutes=45))  # before the close. The last timer is 17 minutes before, a run needs about 5
CONTEST_HOURS = (10, 21)  # UTC. The timers are at 5:37 and 9:37 and later, a day ends at midnight
MONTH_FROM_DAY = 3  # the timers are on the 1st to the 4th
CLOCK = "https://api.github.com/repos/SHIV5125/ai-trading-school/actions/workflows/clock.yml"  # 60 questions an hour are free


@dataclass(frozen=True)
class Job:
    name: str
    branch: str  # where the results are
    due: Callable[[datetime], str | None]  # the file that should be there by now, or "YYYY-MM" for a commit of that month. None: too early or too late
    there: Callable[[str, str], bool] | None = None  # another way to look than `is_there`


def round_due(now: datetime) -> str | None:
    candle = forming_candle(now)
    left = candle + cloud.SIZE - now
    return f"rounds/{cloud.round_file(Path(), candle).name}" if ROUND[0] <= left <= ROUND[1] else None


def contest_due(now: datetime) -> str | None:
    return f"days/{now:%Y-%m-%d}.json" if CONTEST_HOURS[0] <= now.hour < CONTEST_HOURS[1] else None


def month_due(now: datetime) -> str | None:
    return f"{now:%Y-%m}" if now.day >= MONTH_FROM_DAY else None


def clock_lives(*_) -> bool:
    """True as well when the owner switched it off (Disable workflow)."""
    if httpx.get(CLOCK, timeout=20).raise_for_status().json()["state"] != "active":
        return True
    runs = httpx.get(f"{CLOCK}/runs", params={"per_page": 50}, timeout=20).raise_for_status().json()["workflow_runs"]
    return any(run["status"] != "completed" and run["event"] != "schedule" for run in runs)  # GitHub's own timer only looks


JOBS = [Job("ai-traders", cloud.BRANCH, round_due), Job("contest", "contest", contest_due), Job("evolve", "evolution", month_due),
        Job("clock", "", lambda now: f"{now:%Y-%m-%d %H}h", clock_lives)]


def fetch(branch: str) -> str:
    if not (FOLDER / ".git").exists():
        FOLDER.mkdir(parents=True, exist_ok=True)
        cloud.git(FOLDER, "init", "-q")
    (FOLDER / ".git" / "shallow.lock").unlink(missing_ok=True)  # left by a power cut, it would block every later look
    here = f"refs/seen/{branch}"
    cloud.git(FOLDER, "fetch", "-q", "--depth", "1", cloud.REPOSITORY, f"+refs/heads/{branch}:{here}")
    return here


def is_there(result: str, branch: str) -> bool:
    here = fetch(branch)
    if "/" in result:
        return bool(cloud.git(FOLDER, "ls-tree", "--name-only", here, result).strip())
    return cloud.git(FOLDER, "log", "-1", "--format=%cd", "--date=format:%Y-%m", here).strip() >= result


def start(job: Job) -> None:
    here, there = fetch("main"), f"refs/heads/start/{job.name}"
    if cloud.git(FOLDER, "ls-remote", cloud.REPOSITORY, there):  # left by a run that was cancelled. Pushing the same again would start nothing
        cloud.git(FOLDER, "push", "-q", cloud.REPOSITORY, f":{there}")
    cloud.git(FOLDER, "push", "-q", cloud.REPOSITORY, f"{here}:{there}")


def look(now: datetime, settled: set) -> list[str]:
    """Starts what is missing, each only once, so a job that fails is not started again and again."""
    started = []
    for job in JOBS:
        if (result := job.due(now)) is None or (job.name, result) in settled:
            continue
        try:
            if not (job.there or is_there)(result, job.branch):
                start(job)
                started.append(job.name)
            settled.add((job.name, result))
        except (RuntimeError, OSError, subprocess.TimeoutExpired, httpx.HTTPError) as error:  # no internet: the next look tries again
            log.warning("%s: %s: %s", job.name, type(error).__name__, error)
    return started


async def work() -> None:
    settled = set()
    while True:
        await asyncio.sleep(CHECK_SECONDS)
        try:
            if started := await asyncio.to_thread(look, cloud.now(), settled):
                log.info("GitHub's timer did not fire, started: %s", ", ".join(started))
        except Exception as error:
            log.warning("%s: %s", type(error).__name__, error)
