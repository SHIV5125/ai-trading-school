import asyncio
import json
import subprocess
import zipfile

import numpy as np
import pytest

from app.market_data.history import History
from research import ai_school
from research import school_results as r
from research.ai_school import BEFORE, EXAM, PAIRS, PRACTICE, ROUNDS, VARIANTS, live


def prices() -> tuple[History, int]:
    size = BEFORE + ROUNDS
    close = 100 * np.exp(np.cumsum(np.random.default_rng(3).normal(0, 0.01, (2, size)), axis=1))
    opened = np.concatenate([close[:, :1], close[:, :-1]], axis=1)
    time = np.arange(size, dtype=np.int64) * 14_400_000 + 1_773_532_800_000 - BEFORE * 14_400_000
    return History(time, opened, np.maximum(opened, close) * 1.001, np.minimum(opened, close) * 0.999, close, np.ones((2, size))), BEFORE


@pytest.fixture
def account(monkeypatch):
    async def load(part, pair):
        return prices()
    monkeypatch.setattr(r, "load", load)
    return json.loads(json.dumps(asyncio.run(live(VARIANTS["rule"], *prices()))))


def wrong(name, account):
    return asyncio.run(r.problem(name, account, PRACTICE, {}))


def test_only_an_account_that_can_be_worked_out_again_is_taken(account):
    assert len(account["fills"]) > 2  # otherwise the next lines prove nothing
    assert wrong("forecaster-0-0", account) == "" and wrong("rule-5-3", account) == ""
    richer = {**account, "equity": [e * 1.01 for e in account["equity"]]}
    assert "another result" in wrong("rule-0-0", richer)
    bought = next(n for n in account["rounds"] if any(c["action"] == "buy" for c in n["choices"].values()))
    for choice in bought["choices"].values():
        choice.update(action="wait", percent=0)
    assert "another result" in wrong("rule-0-0", account)


def test_unknown_days_versions_and_halves_stay_out(account):
    assert "no such" in wrong("rule-6-0", account) and "no such" in wrong("genius-0-0", account) and "no such" in wrong("rule-0-4", account)
    assert wrong("rule-0-0", {"rounds": account["rounds"]}) == "not finished"


def test_reads_only_the_folders_of_the_school(tmp_path):
    with zipfile.ZipFile(tmp_path / "school.zip", "w") as packed:
        for path in ("practice-1/rule-0-0.json", "practice-1-unfinished/rule-1-0.json", "exam-1/rule-6-0.json", "../practice-1/x.txt", "other.json"):
            packed.writestr(path, "{}")
    assert r.accounts_in(tmp_path / "school.zip") == {"practice-1": {"rule-0-0": {}}, "exam-1": {"rule-6-0": {}}}


def test_the_exam_arrives_with_its_marks_and_its_luck(monkeypatch, tmp_path, capsys):
    """The whole way from the file of the graphics card to the branch. It happens once, so it is rehearsed here."""
    async def load(part, pair):
        return prices()

    async def fine(*_):
        return ""  # tested above, and slow for 72 accounts

    monkeypatch.setattr(ai_school, "load", load)
    monkeypatch.setattr(r, "problem", fine)
    monkeypatch.setattr(r, "REPOSITORY", str(tmp_path / "public"))
    for name, value in (("GIT_CONFIG_COUNT", "2"), ("GIT_CONFIG_KEY_0", "user.name"), ("GIT_CONFIG_VALUE_0", "t"), ("GIT_CONFIG_KEY_1", "user.email"), ("GIT_CONFIG_VALUE_1", "t@t")):
        monkeypatch.setenv(name, value)  # a new computer has no name for git
    git = lambda *command, at=tmp_path: subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", *command], cwd=at, check=True, capture_output=True, text=True).stdout
    git("init", "-q", "--bare", "-b", "school", "public")
    git("clone", "-q", "public", "copy")
    git("commit", "-q", "--allow-empty", "-m", "begin", at=tmp_path / "copy")
    git("push", "-q", "origin", "HEAD:school", at=tmp_path / "copy")
    with zipfile.ZipFile(tmp_path / "school.zip", "w") as packed:
        for name in ("weekly", "small", "rule"):
            lived = json.dumps(asyncio.run(live(VARIANTS[name] | {"rule": True}, *prices())))
            for part in EXAM:
                for pair in range(len(PAIRS)):
                    packed.writestr(f"school/exam-1/{name}-{part}-{pair}.json", lived)
    monkeypatch.setattr("sys.argv", ["school_results", str(tmp_path / "school.zip"), "--upload"])
    asyncio.run(r.main())
    exam = json.loads(git("show", "school:report-exam-1.json", at=tmp_path / "public"))["exam"]
    assert exam["name"] == "weekly" and len(exam["marks"]) == 6 and exam["as good on other days"] == 1.0  # all parts are the same days here
    assert "exam-1 72 accounts in the file, 72 new" in capsys.readouterr().out
