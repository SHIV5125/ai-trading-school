"""The second timer on GitHub (.github/clock.sh, workflows/clock.yml): what it starts at which moment, and that it never ends by itself."""
import json
import os
import shutil
import subprocess
import textwrap
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

SCRIPT = Path(__file__).parents[2] / ".github" / "clock.sh"
CLOCK = SCRIPT.parent / "workflows" / "clock.yml"
WINDOWS = Path("C:/Program Files/Git/bin/bash.exe")  # the "bash" of Windows itself is another program
BASH = str(WINDOWS) if WINDOWS.exists() else shutil.which("bash")
pytestmark = pytest.mark.skipif(BASH is None, reason="no bash here")


def started(moments: list[datetime]) -> set[tuple[datetime, str]]:
    seconds = [str(int(m.timestamp())) for m in moments]
    lines = subprocess.run([BASH, SCRIPT.as_posix(), *seconds], check=True, capture_output=True, text=True).stdout.splitlines()
    return {(datetime.fromtimestamp(int(line.split()[0]), timezone.utc), line.split()[1]) for line in lines}


@pytest.mark.parametrize("pause", [31, 45, 60])  # minutes. More than 31 when GitHub has no free computer for a while
@pytest.mark.parametrize("begin", [0, 7, 14, 21, 28])
def test_no_round_and_no_day_is_missed_whenever_the_clock_begins(begin, pause):
    first = datetime(2026, 12, 31, 0, begin, tzinfo=timezone.utc)
    ticks = [first + timedelta(minutes=pause * k) for k in range(130 * 31 // pause)]
    found = started(ticks)
    rounds = {t.replace(hour=t.hour // 4 * 4, minute=0) for t, job in found if job == "ai-traders.yml"}
    assert rounds >= {datetime(2026, 12, 31, tzinfo=timezone.utc) + timedelta(hours=4 * k) for k in range(16)}
    assert {t.day for t, job in found if job == "contest.yml"} == {31, 1, 2}


def test_the_month_starts_only_in_its_first_evenings():
    at = lambda day, hour: datetime(2027, 1, day, hour, 5, tzinfo=timezone.utc)
    assert {t for t, job in started([at(1, 20), at(1, 21), at(4, 23), at(5, 22)]) if job == "evolve.yml"} == {at(1, 21), at(4, 23)}


def test_every_round_has_a_second_run_in_case_the_first_one_fails():
    first = datetime(2026, 12, 31, 0, 3, tzinfo=timezone.utc)
    rounds = [t.replace(hour=t.hour // 4 * 4, minute=0) for t, job in started([first + timedelta(minutes=31 * k) for k in range(130)]) if job == "ai-traders.yml"]
    assert min(rounds.count(r) for r in set(rounds) if r < datetime(2027, 1, 2, tzinfo=timezone.utc)) == 2


# --- The steps of workflows/clock.yml, with a pretend GitHub ---------------------------------------------------------------------------------

NOW = datetime(2027, 1, 1, 21, 5, tzinfo=timezone.utc)
FAKES = {
    # Fails the first $FAIL times. Answers questions about runs with jq where there is one, as on GitHub, and otherwise with the count from the test.
    "gh": """echo "$*" >> calls
        if [ $(wc -l < calls) -le $FAIL ]; then echo '{"message": "Bad gateway"}'; exit 1; fi
        if [ "$1" = workflow ] && [ -z "$GH_REPO" ]; then echo "not a git repository"; exit 1; fi
        case "$*" in
          *yml/runs*) if command -v jq > /dev/null; then jq -r "${@: -1}" runs.json; else echo $COUNT; fi ;;
          *created_at*) echo $CREATED ;;
          *commits/evolution*) echo $GRADED ;;
        esac""",
    "sleep": "echo $1 >> slept",
    "date": """case "$*" in *-d*) exec /usr/bin/date "$@" ;; *) exec /usr/bin/date -d "@$NOW" "$@" ;; esac""",
}


@pytest.fixture
def github(tmp_path):
    """Runs one step of the workflow, or the script. Returns (did it succeed, what was started, how many seconds it waited)."""
    (tmp_path / "fakes").mkdir()
    for name, body in FAKES.items():
        (tmp_path / "fakes" / name).write_text("#!/bin/bash\n" + textwrap.dedent(body) + "\n", newline="\n")
        (tmp_path / "fakes" / name).chmod(0o755)

    def step(name: str) -> str:
        after = CLOCK.read_text(encoding="utf-8").split(f"- name: {name}\n")[1].split("run: ", 1)[1]
        first, rest = after.split("\n", 1)
        if first != "|":
            return first
        lines = rest.split("\n")
        indent = len(lines[0]) - len(lines[0].lstrip())
        return "\n".join(line[indent:] for line in lines[:next((i for i, line in enumerate(lines) if line.strip() and not line.startswith(" " * indent)), len(lines))])

    def run(name: str | None, fail: int = 0, began: str = "", graded: str = "", runs: tuple = ()):
        for file in ("calls", "slept"):
            (tmp_path / file).write_text("")
        (tmp_path / "runs.json").write_text(json.dumps({"workflow_runs": [{"status": s, "event": e} for s, e in runs]}))
        alive = [r for r in runs if r[0] != "completed" and (r[1] != "schedule" or name is None)]
        (tmp_path / "step.sh").write_text('PATH="$PWD/fakes:$PATH"\n' + (step(name) if name else f'source "{SCRIPT.as_posix()}"'), newline="\n")
        done = subprocess.run([BASH, "-e", "step.sh"], cwd=tmp_path, capture_output=True, text=True, env={
            **os.environ, "FAIL": str(fail), "CREATED": began, "GRADED": graded, "COUNT": str(len(alive)), "NOW": str(int(NOW.timestamp())),
            "GITHUB_REPOSITORY": "a/b", "GITHUB_RUN_ID": "1", "GH_REPO": "a/b" * ("  GH_REPO: ${{ github.repository }}" in CLOCK.read_text(encoding="utf-8"))})
        calls = (tmp_path / "calls").read_text().splitlines()
        return done.returncode == 0, [c.split()[2] for c in calls if c.startswith("workflow run")] if name else done.stdout.split(), sum(map(int, (tmp_path / "slept").read_text().split()))

    return run


def test_the_next_tick_is_started_although_github_does_not_answer_at_first(github):
    assert github("Next tick") == (True, ["clock.yml"], 0)
    worked, tries, seconds = github("Next tick", fail=30)
    assert worked and len(tries) == 31 and seconds >= 1800


def test_an_unanswered_question_does_not_end_the_clock_but_a_missing_wait_timer_does(github):
    half_an_hour_ago = f"{NOW - timedelta(minutes=30):%Y-%m-%dT%H:%M:%SZ}"
    assert github("Stop if nothing held it back", began=half_an_hour_ago)[0]
    assert github("Stop if nothing held it back", began=half_an_hour_ago, fail=5) == (True, [], 300)
    worked, _, seconds = github("Stop if nothing held it back", fail=1000)
    assert worked and seconds >= 20 * 60  # never faster than the wait timer
    assert not github("Stop if nothing held it back", began=f"{NOW - timedelta(minutes=1):%Y-%m-%dT%H:%M:%SZ}")[0]


def test_a_clock_that_stopped_is_started_again_and_never_a_second_one(github):
    look = "Start the clock again if it stopped"
    over, looking = ("completed", "workflow_dispatch"), ("in_progress", "schedule")
    assert github(look, runs=(looking, over))[:2] == (True, ["clock.yml"])
    for status in ("waiting", "queued", "pending", "in_progress"):
        assert github(look, runs=(looking, (status, "workflow_dispatch"), over))[1] == []


def test_the_evolving_brain_is_started_once_a_month(github):
    """Started by the clock, evolve.yml does not look itself whether this month is done. It would run about 24 times."""
    december, january, over, now = "2026-12-26T21:40:39Z", "2027-01-01T21:50:00Z", ("completed", "schedule"), ("in_progress", "schedule")
    assert github(None, graded=december, runs=(over,))[1] == ["evolve.yml"]
    assert github(None, graded=december, runs=(now, over))[1] == [] == github(None, graded=january, runs=(over,))[1]
    assert github(None, graded=december, runs=(over,), fail=9)[1] == ["evolve.yml"]  # no answer: better once too often
