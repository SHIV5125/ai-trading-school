import json
import subprocess
import sys

import pytest

from research import second_pc

windows = pytest.mark.skipif(sys.platform != "win32", reason="the second PC runs Windows")


@pytest.fixture
def home(monkeypatch, tmp_path):
    monkeypatch.setattr(second_pc, "HOME", tmp_path)
    return tmp_path


def sleeper() -> list[str]:
    return [sys.executable, "-c", "import subprocess, sys, time; subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(90)']); time.sleep(90)"]


@windows
def test_stop_ends_what_was_started_and_nothing_else(home):
    other = subprocess.Popen(sleeper())
    try:
        ours = second_pc.launch("ai", sleeper())
        assert second_pc.running() == {"ai": ours.pid}
        second_pc.stop()
        assert ours.wait(10) is not None and second_pc.running() == {} and other.poll() is None
    finally:
        second_pc.end(other.pid)


@windows
def test_a_reused_number_is_not_ours(home):
    other = subprocess.Popen(sleeper())
    try:
        (home / "running.json").write_text(json.dumps({"ai": {"pid": other.pid, "who": "ollama.exe 123"}}))
        second_pc.stop()
        assert other.poll() is None
    finally:
        second_pc.end(other.pid)


def test_it_refuses_to_start_on_the_pc_that_trades(home, monkeypatch, tmp_path):
    (tmp_path / "backend").mkdir()
    (tmp_path / "backend" / ".env").write_text("")
    monkeypatch.setattr(second_pc, "ROOT", tmp_path)
    with pytest.raises(SystemExit, match="PC that trades"):
        second_pc.start("m")
