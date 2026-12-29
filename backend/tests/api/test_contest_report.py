import httpx
import pytest

from app.api import contest

SCORES = {"2027-01-01": {"One AI": {"skill": 0.1, "profit": 0.01, "surprise": "<b>"}, "Stranger": {"skill": 1, "profit": 1}}}


@pytest.fixture
def github(monkeypatch):
    """Answers instead of GitHub."""
    state, real = {"answer": httpx.Response(200, json=SCORES)}, httpx.Client
    monkeypatch.setattr(contest.httpx, "Client", lambda **o: real(transport=httpx.MockTransport(lambda r: state["answer"])))
    monkeypatch.setattr(contest, "_saved", {"next": 0.0, "value": None})
    return state


def test_only_known_contestants_and_numbers_are_shown(github):
    found = contest.read_contest()
    assert found["days"] == 1 and found["next_look"] == 30 and found["contestants"][0]["skill"] == 0.1
    assert "Stranger" not in str(found) and "surprise" not in str(found)


def test_before_the_first_score_there_are_zero_days(github):
    github["answer"] = httpx.Response(404)
    found = contest.read_contest()
    assert found["days"] == 0 and len(found["contestants"]) == 7 and found["contestants"][0]["skill"] is None


def test_the_last_good_answer_survives_a_failure(github):
    good = contest.read_contest()
    for broken in (httpx.Response(500), httpx.Response(200, text="no"), httpx.Response(200, json={"d": {"One AI": 3}}), httpx.Response(200, json=[1])):
        github["answer"], contest._saved["next"] = broken, 0.0
        assert contest.read_contest() == good
