import httpx
import pytest

from app.api import school

DAY = 86_400_000
ONE = {"accounts": 3, "result": -0.02, "market": 0.01, "costs a year": 0.4, "trades a month": 9.5, "t": 1}
REPORT = {"accounts": 24, "traders": {"daily": ONE, "unknown": ONE}, "lines": {"daily": [[0, 10_000], [DAY, 9_800]], "holding": [[0, 10_000], [DAY, 9_900]]}}


@pytest.fixture
def github(monkeypatch):
    state = {"reply": httpx.Response(200, json=REPORT)}
    monkeypatch.setattr(school.httpx, "get", lambda url, **_: httpx.Response(state["reply"].status_code, content=state["reply"].content, request=httpx.Request("GET", url)))
    monkeypatch.setattr(school, "_saved", {"next": 0.0, "value": None})
    return state


def test_only_known_versions_are_shown(github):
    found = school.read_school()
    assert [t["name"] for t in found["traders"]] == ["Decides once a day"] and found["traders"][0]["done"] == 3 / 24 and found["holding"][-1] == [DAY, 9_900]


def test_nothing_before_the_first_day_and_the_last_good_answer_stays(github):
    github["reply"] = httpx.Response(404)
    assert school.read_school() is None
    github["reply"], school._saved["next"] = httpx.Response(200, json=REPORT), 0.0
    good = school.read_school()
    for broken in (httpx.Response(500), httpx.Response(200, text="no"), httpx.Response(200, json={"accounts": 1, "traders": {"daily": {}}})):
        github["reply"], school._saved["next"] = broken, 0.0
        assert good and school.read_school() == good


def test_the_film_shows_the_most_able_trader(github):
    one = lambda words: {"begins": 0, "equity": [10_000, 10_100], "trades": [[0, "BTCUSDT", "buy"]], "thoughts": [[0, words * 300]]}
    github["reply"] = httpx.Response(200, json={**REPORT, "watch": {"daily": one("a"), "daily-large": one("b"), "stranger": one("c")}})
    film = school.read_school()["film"]
    assert film["name"] == "Bigger AI, once a day" and film["thoughts"] == [[0, "b" * 160]] and film["trades"] == [[0, "BTCUSDT", "buy"]]
    quiet = {**one("c"), "trades": []}
    assert school.film({"watch": {"daily": one("a"), "daily-large": quiet}})["name"] == "Decides once a day"  # nothing happens in the other film
    assert school.film({"watch": {"daily-large": quiet}})["name"] == "Bigger AI, once a day" and school.film({}) is None
