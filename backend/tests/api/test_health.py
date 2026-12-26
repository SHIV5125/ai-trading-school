from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

from app.api import main
from app.database.tables import LiveDecision, LiveTrader, NewsStory, OrderBook
from app.live.hire import forming_candle
from app.live.power import Power
from app.market_data.ingest import save

FOUR_HOURS = timedelta(hours=4)


@pytest.fixture
def checks(empty_database, monkeypatch):
    monkeypatch.setattr(main, "last_backup", lambda: datetime.now(timezone.utc))
    monkeypatch.setattr(main, "read_power", lambda: Power(True, 80))  # not whatever this PC is doing right now
    client = TestClient(main.app, base_url="http://localhost")
    return lambda: {c["name"]: c["ok"] for c in client.get("/api/health").json()}


def test_empty_system_reports_problems(checks):
    assert checks() == {"Prices and trading": False, "News": False, "Order book": False, "Backups": True}


def test_running_on_battery_is_a_problem(checks, monkeypatch):
    monkeypatch.setattr(main, "read_power", lambda: Power(False, 39))
    assert checks()["Power"] is False


def test_healthy_system_and_a_missed_decision(checks, empty_database):
    now = datetime.now(timezone.utc)
    last = forming_candle(now) - FOUR_HOURS
    price = {"open": "1", "high": "1", "low": "1", "close": "1", "volume": "1"}
    save([{"symbol": "BTCUSDT", "interval": "4h", "open_time": last, **price}])
    assert checks()["Prices and trading"] is False  # Ethereum is still missing
    save([{"symbol": "ETHUSDT", "interval": "4h", "open_time": last, **price}])
    with empty_database.begin() as db:
        db.add(NewsStory(link="https://a.example", source="A", title="t", summary="", published_at=now))
        db.add(OrderBook(symbol="BTCUSDT", taken_at=now, bid=1, ask=1, buyers={}, sellers={}))
        db.add(LiveTrader(id=1, name="ai", analyst={"model": "m", "reads_news": True}, first_candle=last - 3 * FOUR_HOURS))
    assert checks() == {"Prices and trading": True, "News": True, "Order book": True, "Backups": True, "AI traders": False}
    with empty_database.begin() as db:
        for candle in (last - FOUR_HOURS, last):
            db.add(LiveDecision(trader_id=1, candle=candle, choices={}, reason="r", story_ids=[], prompt="p"))
    assert checks()["AI traders"] is True
