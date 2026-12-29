"""The worker keeps going when something around it is slow, broken or not ready yet."""
import asyncio
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest
from sqlalchemy.exc import OperationalError

from app import service
from app.analyst import cloud
from app.live import worker

CLOSE = datetime(2026, 1, 1, 4, tzinfo=timezone.utc)


class Stop(Exception):
    pass


def test_a_candle_that_closes_during_an_update_is_not_left_for_four_hours(monkeypatch):
    clock, updates = {"now": CLOSE - timedelta(seconds=10)}, []

    async def slow_update():
        updates.append(clock["now"])
        clock["now"] += timedelta(seconds=20)  # the prices were read before the close, the update ends after it
        if len(updates) == 2:
            raise worker.RecordChanged  # the only error that ends the loop

    async def sleep(seconds):
        clock["now"] += timedelta(seconds=seconds)

    monkeypatch.setattr(worker, "datetime", SimpleNamespace(now=lambda _: clock["now"]))
    monkeypatch.setattr(worker, "asyncio", SimpleNamespace(sleep=sleep))
    monkeypatch.setattr(worker, "catch_up", slow_update)
    with pytest.raises(worker.RecordChanged):
        asyncio.run(worker.work(once=False))
    assert updates[1] - CLOSE < timedelta(minutes=1)


def test_the_worker_waits_for_a_database_that_is_still_starting(monkeypatch):
    tries = []

    class Database:
        def connect(self):
            tries.append(1)
            if len(tries) < 3:
                raise OperationalError("connect", {}, Exception("the database system is starting up"))
            raise Stop

    monkeypatch.setattr(worker, "engine", Database())
    monkeypatch.setattr("time.sleep", lambda _: None)
    with pytest.raises(Stop):
        worker.main()
    assert len(tries) == 3


@pytest.fixture
def github(monkeypatch, tmp_path):
    """A small copy of the public branch on this disk."""
    run = lambda *command, at=tmp_path: subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", *command], cwd=at, check=True, capture_output=True)
    run("init", "-q", "--bare", "-b", cloud.BRANCH, "public")
    run("clone", "-q", "public", "first")
    (tmp_path / "first" / "traders.json").write_text("[]")
    run("add", ".", at=tmp_path / "first")
    run("commit", "-q", "-m", "start", at=tmp_path / "first")
    run("push", "-q", "origin", f"HEAD:{cloud.BRANCH}", at=tmp_path / "first")
    monkeypatch.setattr(cloud, "REPOSITORY", str(tmp_path / "public"))
    monkeypatch.setattr(cloud, "COPY", tmp_path / "copy")

    async def bring():
        cloud.refresh_copy()
        return 0

    async def nothing(*_):
        return 0

    monkeypatch.setattr(cloud, "bring", bring)
    monkeypatch.setattr(worker, "ingest", nothing)
    monkeypatch.setattr(worker, "update_all", lambda: updated.append(1) or [])
    updated = []
    asyncio.run(worker.catch_up())
    assert updated == [1]
    return updated


@pytest.mark.parametrize("damage", ["a lock left by a power cut", "half a clone"])
def test_a_broken_copy_of_the_decisions_does_not_stop_all_traders(github, damage):
    if damage == "half a clone":
        (cloud.COPY / ".git" / "HEAD").write_bytes(b"\0" * 20)
    else:
        (cloud.COPY / ".git" / "index.lock").write_text("")
    asyncio.run(worker.catch_up())
    assert len(github) == 2 and (cloud.COPY / "traders.json").exists()


def test_without_github_nothing_is_worked_out_and_the_copy_stays(github, monkeypatch, tmp_path):
    (tmp_path / "public").rename(tmp_path / "gone")
    with pytest.raises(RuntimeError):
        asyncio.run(worker.catch_up())
    assert len(github) == 1 and [p.name for p in tmp_path.glob("copy*")] == ["copy"]


@pytest.mark.skipif(sys.platform != "win32", reason="only Windows refuses to rename an open file")
def test_a_big_log_that_someone_is_reading_does_not_stop_the_start(monkeypatch, tmp_path):
    started = []
    monkeypatch.setattr(service, "LOGS", tmp_path)
    monkeypatch.setattr(service, "LARGEST_LOG", 3)
    monkeypatch.setattr(service.runpy, "run_module", lambda *_, **__: started.append(1))
    monkeypatch.setattr(sys, "argv", ["service", "worker"])
    monkeypatch.setattr(sys, "stdout", sys.stdout)
    monkeypatch.setattr(sys, "stderr", sys.stderr)
    (tmp_path / "worker.log").write_text("old messages")
    with (tmp_path / "worker.log").open():
        service.main()
    sys.stdout.close()
    assert started == [1]


def test_a_broken_copy_never_touches_the_project_around_it(github, tmp_path):
    """The copy lies inside the project, which has the same `origin`. Git searches upwards when the copy is no repository."""
    run = lambda *command: subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", *command], cwd=tmp_path, check=True, capture_output=True, text=True).stdout
    run("init", "-q", "-b", "main")
    run("remote", "add", "origin", str(tmp_path / "public"))
    (tmp_path / "work.txt").write_text("saved")
    run("add", "work.txt")
    run("commit", "-q", "-m", "work")
    before = run("rev-parse", "main")
    (tmp_path / "work.txt").write_text("not saved yet")
    (cloud.COPY / ".git" / "HEAD").write_bytes(b"\0" * 20)
    asyncio.run(worker.catch_up())
    assert run("rev-parse", "main") == before and (tmp_path / "work.txt").read_text() == "not saved yet"
