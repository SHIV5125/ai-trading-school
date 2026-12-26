"""Training can use another candle size without touching live trading."""
from datetime import datetime, timezone

import pytest
from sqlalchemy import select

from app.config import settings
from app.database.tables import Brain, LiveTrader
from app.engine.rules import Rules
from app.live.hire import hire
from app.market_data.history import load_history
from app.market_data.ingest import save
from app.training.lessons import rules_for


def test_breaks_last_equally_long_and_live_rules_are_untouched():
    assert rules_for("4h") == Rules() and settings.interval == "4h"
    hourly = rules_for("1h")
    assert (hourly.cooldown_candles, hourly.pause_candles) == (24, 720)
    assert hourly._replace(cooldown_candles=6, pause_candles=180) == Rules()


def candle(interval, hour, price):
    return {"symbol": "BTCUSDT", "interval": interval, "open_time": datetime(2026, 1, 1, hour, tzinfo=timezone.utc),
            "open": price, "high": price, "low": price, "close": price, "volume": 1}


def test_hourly_candles_never_reach_live_trading(empty_database):
    save([candle("4h", 0, 100), candle("4h", 4, 101)])
    save([candle("1h", n, 500) for n in range(6)])
    assert load_history(("BTCUSDT",)).close.tolist() == [[100, 101]]
    assert load_history(("BTCUSDT",), "1h").close.tolist() == [[500] * 6]


def test_a_trader_trained_on_other_candles_cannot_be_hired(empty_database):
    with empty_database.begin() as db:
        db.add(Brain(id=1, name="hourly", members=[], settings={"interval": "1h"}, exam={}))
    with pytest.raises(SystemExit, match="1h"):
        hire(1, "wrong")
    with empty_database() as db:
        assert db.scalars(select(LiveTrader)).all() == []
