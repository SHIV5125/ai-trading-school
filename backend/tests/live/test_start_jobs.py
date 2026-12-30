import subprocess
from datetime import datetime, timezone

import httpx
import pytest

from app.analyst import cloud
from app.live import start_jobs


def at(day, hour, minute=0):
    return datetime(2026, 12, day, hour, minute, tzinfo=timezone.utc)


def test_when_each_result_should_be_there():
    assert start_jobs.round_due(at(30, 3, 0)) is None  # GitHub's own timer comes first
    assert start_jobs.round_due(at(30, 3, 20)) == "rounds/2026-12-30T0000Z.json"
    assert start_jobs.round_due(at(30, 3, 55)) is None  # too late to finish before the close
    assert start_jobs.contest_due(at(30, 9, 50)) is None and start_jobs.contest_due(at(30, 10, 5)) == "days/2026-12-30.json"
    assert start_jobs.contest_due(at(30, 21, 5)) is None
    assert start_jobs.month_due(at(2, 23)) is None and start_jobs.month_due(at(3, 0)) == "2026-12"


@pytest.fixture
def github(tmp_path, monkeypatch):
    """A public repository on this disk: the contest has one day, the round and the month are missing."""
    for name in ("GIT_AUTHOR_NAME", "GIT_COMMITTER_NAME", "GIT_AUTHOR_EMAIL", "GIT_COMMITTER_EMAIL"):
        monkeypatch.setenv(name, "t")
    monkeypatch.setenv("GIT_COMMITTER_DATE", "2026-11-05T12:00:00Z")
    run = lambda *command, folder="public": subprocess.run(["git", *command], cwd=tmp_path / folder, check=True, capture_output=True, text=True).stdout
    run("init", "-q", "--bare", "-b", "main", "public", folder=".")
    run("clone", "-q", "public", "pc", folder=".")
    for branch, file in (("main", "code/a"), ("decisions", "rounds/2026-12-29T2000Z.json"), ("contest", "days/2026-12-30.json"), ("evolution", "record/a")):
        run("checkout", "-q", "--orphan", branch, folder="pc")
        (tmp_path / "pc" / file).parent.mkdir(exist_ok=True)
        (tmp_path / "pc" / file).write_text(branch)
        run("add", file, folder="pc")
        run("commit", "-q", "-m", branch, folder="pc")
        run("push", "-q", "origin", branch, folder="pc")
    monkeypatch.setattr(cloud, "REPOSITORY", (tmp_path / "public").as_uri())
    monkeypatch.setattr(start_jobs, "FOLDER", tmp_path / "copy")
    answers = {"state": "active", "workflow_runs": [{"status": "waiting", "event": "workflow_dispatch"}]}
    monkeypatch.setattr(httpx, "get", lambda url, **_: httpx.Response(200, json=answers, request=httpx.Request("GET", url)))
    run.answers = answers
    return run


def test_only_missing_results_start_a_job_and_only_once(github):
    settled = set()
    assert start_jobs.look(at(30, 11, 30), settled) == ["ai-traders", "evolve"]
    assert github("for-each-ref", "--format=%(refname)", "refs/heads/start").split() == ["refs/heads/start/ai-traders", "refs/heads/start/evolve"]
    assert github("rev-parse", "start/evolve") == github("rev-parse", "main")
    assert start_jobs.look(at(30, 11, 31), settled) == []
    assert start_jobs.look(at(30, 15, 30), settled) == ["ai-traders"]  # the next round


def test_a_branch_left_by_a_cancelled_run_does_not_block_the_next_start(github, tmp_path):
    hook = tmp_path / "public" / "hooks" / "post-receive"
    hook.write_text("#!/bin/sh\nwhile read old new ref; do echo $new $ref >> ../events; done\n")
    hook.chmod(0o755)
    settled = set()
    start_jobs.look(at(30, 11, 30), settled)
    (start_jobs.FOLDER / ".git" / "shallow.lock").write_text("")
    assert start_jobs.look(at(30, 15, 30), settled) == ["ai-traders"]
    started = [line for line in (tmp_path / "events").read_text().splitlines() if line.endswith("start/ai-traders") and set(line.split()[0]) != {"0"}]
    assert len(started) == 2


def test_without_internet_it_tries_again(github, monkeypatch):
    def no_internet(*_, **__):
        raise httpx.ConnectError("no internet")

    settled, there, answer = set(), cloud.REPOSITORY, httpx.get
    monkeypatch.setattr(cloud, "REPOSITORY", there + "-gone")
    monkeypatch.setattr(httpx, "get", no_internet)
    assert start_jobs.look(at(30, 11, 30), settled) == [] and not settled
    monkeypatch.setattr(cloud, "REPOSITORY", there)
    monkeypatch.setattr(httpx, "get", answer)
    assert start_jobs.look(at(30, 11, 31), settled) == ["ai-traders", "evolve"]


@pytest.mark.parametrize(("state", "runs", "starts"), [
    ("active", [("completed", "workflow_dispatch"), ("in_progress", "schedule")], True),
    ("active", [("waiting", "workflow_dispatch")], False),
    ("disabled_manually", [("completed", "workflow_dispatch")], False),  # the owner switched it off
])
def test_a_second_timer_that_stopped_is_started_again_once_an_hour(github, state, runs, starts):
    github.answers |= {"state": state, "workflow_runs": [{"status": s, "event": e} for s, e in runs]}
    settled = {("evolve", "2026-12"), ("contest", "days/2026-12-30.json")}
    assert start_jobs.look(at(30, 13, 5), settled) == ["clock"] * starts
    assert start_jobs.look(at(30, 13, 6), settled) == []
    assert github("for-each-ref", "--format=%(refname)", "refs/heads/start").split() == ["refs/heads/start/clock"] * starts
    assert start_jobs.look(at(30, 14, 5), settled) == ["clock"] * starts


def test_no_answer_about_the_second_timer_disturbs_no_other_job(github, monkeypatch):
    def refused(url, **_):
        return httpx.Response(403, request=httpx.Request("GET", url))  # too many questions this hour

    monkeypatch.setattr(httpx, "get", refused)
    assert start_jobs.look(at(30, 11, 30), set()) == ["ai-traders", "evolve"]
