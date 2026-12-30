from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

from app.analyst import desk
from app.api import main
from app.database.tables import LiveCandle, LiveDecision, LiveTrader, NewsStory
from app.live import laptop
from app.live.hire import forming_candle
from app.market_data.ingest import save

FOUR_HOURS = timedelta(hours=4)


@pytest.fixture
def checks(empty_database, monkeypatch):
    monkeypatch.setattr(main, "last_backup", lambda: datetime.now(timezone.utc))
    monkeypatch.setattr(laptop, "free_memory", lambda: 2.0)
    monkeypatch.setattr(laptop, "free_disk", lambda: 100.0)
    monkeypatch.setattr(main.github_jobs, "problem", lambda now: "")
    monkeypatch.setattr(main, "GRACE", FOUR_HOURS * 0)  # otherwise the answer is another one in the first minutes after a round
    client = TestClient(main.app, base_url="http://localhost")
    return lambda: {c["name"]: c["ok"] for c in client.get("/api/health").json()}


def test_empty_system_reports_problems(checks):
    assert checks() == {"Prices and trading": False, "News": False, "Backups": True, "Laptop": True, "Jobs on GitHub": True}


def test_healthy_system_and_a_missed_decision(checks, empty_database):
    now = datetime.now(timezone.utc)
    last = forming_candle(now) - FOUR_HOURS
    price = {"open": "1", "high": "1", "low": "1", "close": "1", "volume": "1"}
    save([{"symbol": "BTCUSDT", "interval": "4h", "open_time": last, **price}])
    assert checks()["Prices and trading"] is False  # Ethereum is still missing
    save([{"symbol": "ETHUSDT", "interval": "4h", "open_time": last, **price}])
    with empty_database.begin() as db:
        db.add(NewsStory(link="https://a.example", source="A", title="t", summary="", published_at=now))
        db.add(LiveTrader(id=1, name="ai", analyst={"model": "m", "reads_news": True}, first_candle=last - 3 * FOUR_HOURS))
        db.flush()
        db.add(LiveCandle(trader_id=1, candle=last - FOUR_HOURS, equity=1, cash=1, positions={}, orders={}))
    assert checks()["Prices and trading"] is False  # prices arrive, but this trader stands still, as when GitHub cannot be reached
    with empty_database.begin() as db:
        db.add(LiveCandle(trader_id=1, candle=last, equity=1, cash=1, positions={}, orders={}))
        db.add(LiveTrader(id=2, name="hired just now", analyst={"model": "m", "reads_news": True}, first_candle=last + FOUR_HOURS))
    assert checks() == {"Prices and trading": True, "News": True, "Backups": True, "Laptop": True, "Jobs on GitHub": True, "AI traders": False}
    with empty_database.begin() as db:
        for candle in (last - FOUR_HOURS, last):
            db.add(LiveDecision(trader_id=1, candle=candle, choices={}, reason="r", story_ids=[], prompt="p"))
    assert checks()["AI traders"] is True


def test_a_good_round_does_not_hide_a_long_gap(checks, empty_database, monkeypatch):
    monkeypatch.setattr(desk, "ON_GITHUB", datetime(2026, 1, 1, tzinfo=timezone.utc))
    last = forming_candle(datetime.now(timezone.utc)) - FOUR_HOURS
    with empty_database.begin() as db:
        db.add(LiveTrader(id=1, name="ai", analyst={"model": "m"}, first_candle=last - 100 * FOUR_HOURS))
        db.add(LiveTrader(id=2, name="once a day", analyst={"model": "m", "daily": True}, first_candle=last + FOUR_HOURS))
        db.flush()
        for n in [*range(0, 30), *range(37, 60)]:  # 7 rounds are missing
            db.add(LiveDecision(trader_id=1, candle=last - n * FOUR_HOURS, choices={}, reason="", story_ids=[], prompt=""))
    assert desk.missed_this_week(last) == 7 and checks()["AI traders"] is False
    with empty_database.begin() as db:
        db.add(LiveDecision(trader_id=1, candle=last - 30 * FOUR_HOURS, choices={}, reason="", story_ids=[], prompt=""))
    assert desk.missed_this_week(last) == 6 and checks()["AI traders"] is True  # a few can happen


def test_one_that_only_waits_because_of_a_fault_is_reported(checks, empty_database):
    last = forming_candle(datetime.now(timezone.utc)) - FOUR_HOURS
    with empty_database.begin() as db:
        db.add(LiveTrader(id=1, name="ai", analyst={"model": "m", "careful": True}, first_candle=last - 3 * FOUR_HOURS))
        db.flush()
        for n, prompt in enumerate(["(Read its account correctly at try 1.)", desk.BLOCKED]):
            db.add(LiveDecision(trader_id=1, candle=last - (2 - n) * FOUR_HOURS, choices={}, reason="", story_ids=[], prompt=f"q\n\n{prompt}"))
    assert desk.blocked() == []  # once can happen
    with empty_database.begin() as db:
        db.add(LiveDecision(trader_id=1, candle=last, choices={}, reason="", story_ids=[], prompt=f"q\n\n{desk.BLOCKED}"))
    assert desk.blocked() == ["ai"] and checks()["AI traders"] is False


@pytest.mark.parametrize(("memory", "disk", "words"), [(2.0, 100.0, ""), (None, 100.0, ""), (0.2, 100.0, "memory"), (0.2, 3.0, "disk")])
def test_a_full_laptop_is_reported(monkeypatch, memory, disk, words):
    monkeypatch.setattr(laptop, "free_memory", lambda: memory)
    monkeypatch.setattr(laptop, "free_disk", lambda: disk)
    assert words in laptop.problem() and bool(words) == bool(laptop.problem())


def test_the_real_numbers_can_be_read():
    assert laptop.free_disk() > 0 and (laptop.free_memory() is None or laptop.free_memory() > 0)


def test_right_after_a_round_a_missed_older_round_is_no_alarm(checks, empty_database, monkeypatch):
    last = forming_candle(datetime.now(timezone.utc)) - FOUR_HOURS
    monkeypatch.setattr(main, "_due", lambda now: last - FOUR_HOURS)  # as in the first minutes after a round
    with empty_database.begin() as db:
        db.add(LiveTrader(id=1, name="ai", analyst={"model": "m", "reads_news": True}, first_candle=last - 3 * FOUR_HOURS))
    assert checks()["AI traders"] is False
    with empty_database.begin() as db:
        db.add(LiveDecision(trader_id=1, candle=last, choices={}, reason="r", story_ids=[], prompt="p"))
    assert checks()["AI traders"] is True
