import pytest
from fastapi.testclient import TestClient

from app.api import main

TABLE = """# Everything tested
**Passed: {passed}.**

| Idea | Market | Result |
|---|---|---|
{rows}

More text.
"""


@pytest.fixture
def ask(tmp_path, monkeypatch):
    """The endpoint's answer to a file with these rows, or to this whole text."""
    file = tmp_path / "tested.md"
    monkeypatch.setattr(main, "TESTED", file)

    def answer(rows=None, passed="nothing", text=None):
        if text is not None or rows is not None:
            file.write_text(text if text is not None else TABLE.format(rows=rows, passed=passed), encoding="utf-8")
        return TestClient(main.app, base_url="http://localhost").get("/api/ideas").json()

    return answer


def test_every_row_is_one_idea_and_a_double_row_is_two(ask):
    found = ask("| Funding fees; holding less | 2 coins | narrow fail; fail |\n| Trend, buy only / both ways | **50** coins | fail / fail |")
    assert [(i["name"], i["market"], i["status"]) for i in found] == [
        ("Funding fees", "2 coins", "close"), ("Holding less", "2 coins", "failed"), ("Trend, buy only / both ways", "50 coins", "failed")]


@pytest.mark.parametrize(("result", "status"), [
    ("weak, nothing convincing", "failed"), ("real pattern, smaller than costs", "failed"), ("fail: +44% in 4 years", "failed"),
    ("ranks well, money REJECTED by the skeptic", "close"), ("exam failed narrowly", "close"), ("running since 30 December", "now"),
    ("passed, SURVIVED the skeptic", "passed"), ("passed, the skeptic still has to look", "now"),
    ("passed 2 marks, failed 3", "failed"), ("passed, not SURVIVED", "failed"), ("nobody knows", "failed"),
    ("not run: too weak, found in 27% of cases", "unknown"), ("no verdict: the test is too weak", "unknown"), ("too weak to test", "unknown"), ("weak, and not run again", "failed"),
])
def test_only_a_clear_pass_is_shown_as_one(ask, result, status):
    assert ask(f"| A | B | {result} |", passed="one idea")[0]["status"] == status


def test_nothing_passes_while_the_file_says_so(ask):
    assert ask("| A | B | passed, SURVIVED |")[0]["status"] == "now"


@pytest.mark.parametrize("text", ["", "no table here", "| one line |", "| Idea | Market | Result |\n|---|---|---|\n", "| Idea | Result |\n|---|---|\n| A | fail |\n",
                                  "| Idea | Market | Result |\n|---|---|---|\n| A | fail |\n", "| Idea | Market | Result |\n|---|---|---|\n| | B | fail |\n"])
def test_a_changed_or_missing_file_gives_nothing(ask, text):
    assert ask() is None
    assert ask(text=text) is None


def test_the_real_file_can_be_read():
    found = main.ideas()
    assert found and {i["status"] for i in found} <= {"failed", "close", "unknown", "now", "passed"}
