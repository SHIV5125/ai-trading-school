import httpx
import pytest

from app.api import past_days

FILES = {"tree": [{"path": "answers.jsonl"}, {"path": "picks/qwen-4b"}, *({"path": f"picks/qwen-4b/{k}.json"} for k in range(7)), {"path": "picks/gpt-oss-20b/1.json"}]}


@pytest.fixture
def github(monkeypatch):
    """Answers instead of GitHub: the list of files, and the result once there is one."""
    state, real = {"files": httpx.Response(200, json=FILES), "result": httpx.Response(404)}, httpx.Client
    monkeypatch.setattr(past_days.httpx, "Client", lambda **o: real(transport=httpx.MockTransport(lambda r: state["result" if "result.json" in str(r.url) else "files"])))
    monkeypatch.setattr(past_days, "_saved", {"next": 0.0, "value": None})
    return state


def test_answered_days_are_counted_and_nothing_is_judged_early(github):
    rows = past_days.read_progress()["ais"]
    assert [r["done"] for r in rows] == [7, 0, 1] and all(r["day"] is None and r["week"] is None for r in rows)


def test_the_result_is_shown_once_it_exists(github):
    github["files"] = httpx.Response(200, json={"tree": [*FILES["tree"], {"path": "result.json"}]})
    github["result"] = httpx.Response(200, json={"qwen-4b": {"skill": 0.01, "passed": False, "t": 1, "week": {"skill": 0.03, "passed": True, "x": "<b>"}}})
    rows = past_days.read_progress()["ais"]
    assert rows[0]["day"] == {"skill": 0.01, "passed": False} and rows[0]["week"] == {"skill": 0.03, "passed": True} and rows[1]["day"] is None


def test_the_last_good_answer_survives_a_failure(github):
    good = past_days.read_progress()
    for broken in (httpx.Response(403), httpx.Response(200, text="no"), httpx.Response(200, json={"tree": [1]})):
        github["files"], past_days._saved["next"] = broken, 0.0
        assert past_days.read_progress() == good
