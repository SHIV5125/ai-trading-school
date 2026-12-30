from types import SimpleNamespace

import pytest

from research import graphics_card as g


def test_whole_comparisons_first_and_nothing_twice():
    jobs = g.work(["a", "b"], lambda account: account == "b-0-0")
    assert jobs[:4] == [("a", 0, 0), ("a", 1, 0), ("b", 1, 0), ("a", 2, 0)] and len(jobs) == 2 * 6 * 4 - 1


def run(monkeypatch, tmp_path, names):
    """Everything outside is made up: two cards, nothing saved yet. Gives back the commands that would live the accounts."""
    commands, answer = [], SimpleNamespace(stdout="GPU 0\nGPU 1\n", stderr="", returncode=0)
    monkeypatch.setattr(g.subprocess, "run", lambda command, **_: commands.append(command) or answer)
    monkeypatch.setattr(g, "start_model", lambda card, port: f"http://127.0.0.1:{port}")
    monkeypatch.setattr(g, "warm_up", lambda address, model: "")
    monkeypatch.setattr(g.httpx, "post", lambda *_, **__: SimpleNamespace(raise_for_status=lambda: None))
    monkeypatch.setattr(g.httpx, "head", lambda *_, **__: SimpleNamespace(status_code=404))
    monkeypatch.setattr(g.httpx, "get", lambda *_, **__: SimpleNamespace(status_code=404))
    (tmp_path / "school").mkdir()
    g.main(1, tmp_path / "school", names)
    return [c[3:] for c in commands if "research.ai_school" in c]


def test_practice_never_touches_the_exam_days(monkeypatch, tmp_path):
    lived = run(monkeypatch, tmp_path, ["weekly", "mirror"])
    assert len(lived) == 48 and all(int(c[2]) < 6 and "--exam" not in c and c[4].endswith("practice-1") for c in lived)


def test_the_exam_is_for_one_version_with_its_two_comparisons(monkeypatch, tmp_path):
    lived = run(monkeypatch, tmp_path, ["exam", "weekly"])
    assert len(lived) == 72 and {c[1] for c in lived} == {"weekly", "small", "rule"}
    assert all(int(c[2]) in range(6, 12) and c[-1] == "--exam" and c[4].endswith("exam-1") for c in lived)
    with pytest.raises(AssertionError):
        g.main(1, tmp_path, ["exam", "weekly", "mirror"])
