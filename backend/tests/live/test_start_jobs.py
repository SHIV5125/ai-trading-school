import subprocess
from datetime import datetime, timezone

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
    settled, there = set(), cloud.REPOSITORY
    monkeypatch.setattr(cloud, "REPOSITORY", there + "-gone")
    assert start_jobs.look(at(30, 11, 30), settled) == [] and not settled
    monkeypatch.setattr(cloud, "REPOSITORY", there)
    assert start_jobs.look(at(30, 11, 31), settled) == ["ai-traders", "evolve"]
