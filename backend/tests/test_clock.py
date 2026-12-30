"""The second timer on GitHub (.github/clock.sh): what it starts at which moment."""
import shutil
import subprocess
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

SCRIPT = Path(__file__).parents[2] / ".github" / "clock.sh"
WINDOWS = Path("C:/Program Files/Git/bin/bash.exe")  # the "bash" of Windows itself is another program
BASH = str(WINDOWS) if WINDOWS.exists() else shutil.which("bash")
pytestmark = pytest.mark.skipif(BASH is None, reason="no bash here")


def started(moments: list[datetime]) -> set[tuple[datetime, str]]:
    seconds = [str(int(m.timestamp())) for m in moments]
    lines = subprocess.run([BASH, SCRIPT.as_posix(), *seconds], check=True, capture_output=True, text=True).stdout.splitlines()
    return {(datetime.fromtimestamp(int(line.split()[0]), timezone.utc), line.split()[1]) for line in lines}


@pytest.mark.parametrize("begin", [0, 7, 14, 21, 28])
def test_no_round_and_no_day_is_missed_whenever_the_clock_begins(begin):
    first = datetime(2026, 12, 31, 0, begin, tzinfo=timezone.utc)
    ticks = [first + timedelta(minutes=31 * k) for k in range(130)]
    found = started(ticks)
    rounds = {t.replace(hour=t.hour // 4 * 4, minute=0) for t, job in found if job == "ai-traders.yml"}
    assert rounds >= {datetime(2026, 12, 31, tzinfo=timezone.utc) + timedelta(hours=4 * k) for k in range(16)}
    assert {t.day for t, job in found if job == "contest.yml"} == {31, 1, 2}


def test_the_month_starts_only_in_its_first_evenings():
    at = lambda day, hour: datetime(2027, 1, day, hour, 5, tzinfo=timezone.utc)
    assert {t for t, job in started([at(1, 20), at(1, 21), at(4, 23), at(5, 22)]) if job == "evolve.yml"} == {at(1, 21), at(4, 23)}
