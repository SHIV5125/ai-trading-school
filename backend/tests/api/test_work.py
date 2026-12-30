"""The list of jobs that run on GitHub right now."""
import httpx
import pytest

from app.api import work


def run(number, name, branch="main", status="in_progress", since="2026-12-30T07:02:00Z"):
    return {"id": number, "name": name, "head_branch": branch, "status": status, "run_started_at": since}


@pytest.fixture
def github(monkeypatch):
    state, real = {"in_progress": [], "queued": [], "fails": False}, httpx.Client
    answer = lambda r: httpx.Response(403 if state["fails"] else 200, json={"workflow_runs": state[r.url.params["status"]]})
    monkeypatch.setattr(work.httpx, "Client", lambda **o: real(transport=httpx.MockTransport(answer)))
    monkeypatch.setattr(work, "_saved", {"next": 0.0, "value": [], "read": 0.0})
    return state


def test_jobs_have_plain_names_and_housekeeping_is_hidden(github):
    github["in_progress"] = [run(1, "Check"), run(2, "Research", "research/form_test", since="2026-12-30T10:33:00Z"), run(3, "Past days"), run(4, "<b>", "research/<b>", since="2026-12-30T11:00:00Z")]
    github["queued"] = [run(5, "AI school", status="queued", since="2026-12-30T10:40:00Z"), run(6, "Clock", status="queued")]
    jobs = work.read_work()
    assert [j["title"] for j in jobs] == ["Three AIs answer past days", "Teaches traders to say why", "Tests an idea", "AI traders at school"]
    assert [j["in_line"] for j in jobs] == [False, False, False, True] and jobs[0]["since"] == "2026-12-30T07:02:00+00:00"


def test_the_last_answer_is_kept_for_half_an_hour(github, monkeypatch):
    github["in_progress"] = [run(3, "Past days")]
    work.read_work()
    github["fails"] = True
    work._saved["next"] = 0.0
    assert len(work.read_work()) == 1
    work._saved["read"] -= work.OLD
    assert work.read_work() == []
