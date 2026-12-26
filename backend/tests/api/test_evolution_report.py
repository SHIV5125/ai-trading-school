import httpx
import pytest

from app.api import evolution

RECORD = {"updated": "2027-01-01T00:00:00+00:00", "days": 5, "return": 0.01, "trades": 2, "random_as_good": 0.4, "passed": False, "months": [{}], "surprise": "<b>"}


@pytest.fixture
def github(monkeypatch):
    """Answers instead of GitHub. Change `reply` to change what it says."""
    state = {"reply": lambda request: httpx.Response(200, json=RECORD)}
    real = httpx.Client
    monkeypatch.setattr(evolution.httpx, "Client", lambda **o: real(transport=httpx.MockTransport(lambda r: state["reply"](r))))
    monkeypatch.setattr(evolution, "_saved", {"next": 0.0, "value": None})
    return state


def test_report_keeps_only_known_numbers(github):
    report = evolution.read_report()
    assert [r["name"] for r in report["records"]] == ["Bitcoin and Ethereum", "20 coins"]
    assert "surprise" not in report["records"][0]["result"] and report["records"][0]["result"]["days"] == 5


def test_a_missing_second_record_is_fine(github):
    github["reply"] = lambda r: httpx.Response(404) if "20_coins" in str(r.url) else httpx.Response(200, json=RECORD)
    assert len(evolution.read_report()["records"]) == 1


def test_the_last_good_report_survives_a_failure(github):
    good = evolution.read_report()
    evolution._saved["next"] = 0.0
    for broken in (httpx.Response(500), httpx.Response(200, text="not json"), httpx.Response(200, json={"updated": "x"})):
        github["reply"] = lambda r, answer=broken: answer
        evolution._saved["next"] = 0.0
        assert evolution.read_report() == good
