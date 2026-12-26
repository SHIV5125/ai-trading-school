"""Runs the live trader against a real (test) PostgreSQL database."""
from datetime import datetime, timedelta, timezone

import numpy as np
import pytest
from sqlalchemy import func, select, update

from app.database.tables import Brain, Candle, LiveCandle, LiveFill, LiveTrader
from app.live.paper_trader import RecordChanged, update_all
from app.market_data.ingest import save
from app.traders.brain import WEIGHTS

FIRST = datetime(2025, 1, 1, tzinfo=timezone.utc)
HIRED_AT, STOPPED_AT, TOTAL = 300, 450, 600


def made_up_candles(symbol, seed):
    random = np.random.default_rng(seed)
    close = 100 * np.exp(np.cumsum(random.normal(0, 0.02, TOTAL)))
    opens = np.concatenate([close[:1], close[:-1]])
    return [
        {"symbol": symbol, "interval": "4h", "open_time": FIRST + timedelta(hours=4 * i), "open": f"{o:.8f}",
         "high": f"{max(o, c) * 1.01:.8f}", "low": f"{min(o, c) * 0.99:.8f}", "close": f"{c:.8f}", "volume": "5"}
        for i, (o, c) in enumerate(zip(opens, close))
    ]


@pytest.fixture
def market(empty_database):
    """Two coins with prices up to the stop, and a trader hired earlier. Returns (Session, later prices)."""
    coins = [made_up_candles("BTCUSDT", 1), made_up_candles("ETHUSDT", 2)]
    for candles in coins:
        assert save(candles[:STOPPED_AT]) == STOPPED_AT
    with empty_database.begin() as db:
        weights = np.random.default_rng(3).normal(0, 0.7, WEIGHTS).tolist()
        db.add(Brain(id=1, name="b", members=[{"style": "allround", "weights": weights}], settings={}, exam={}))
        db.flush()
        db.add(LiveTrader(id=1, name="t", brain_id=1, first_candle=FIRST + timedelta(hours=4 * HIRED_AT)))
    return empty_database, [candles[STOPPED_AT:] for candles in coins]


def records(Session):
    with Session() as db:
        candles = [(c.candle, c.equity, c.cash, c.positions, c.orders) for c in db.scalars(select(LiveCandle).order_by(LiveCandle.candle))]
        fills = [(f.number, f.candle, f.symbol, f.reason, f.price, f.quantity) for f in db.scalars(select(LiveFill).order_by(LiveFill.number))]
    return candles, fills


def test_saving_candles_twice_adds_nothing(market):
    Session, _ = market
    assert save(made_up_candles("BTCUSDT", 1)[:STOPPED_AT]) == 0
    with Session() as db:
        assert db.scalar(select(func.count()).select_from(Candle)) == 2 * STOPPED_AT


def test_stopping_and_catching_up_gives_the_same_record_as_never_stopping(market):
    Session, later = market
    update_all()
    early_candles, early_fills = records(Session)
    assert len(early_candles) == STOPPED_AT - HIRED_AT
    assert update_all() == []

    for candles in later:
        save(candles)
    update_all()
    candles, fills = records(Session)
    assert len(candles) == TOTAL - HIRED_AT
    assert candles[: len(early_candles)] == early_candles
    assert fills[: len(early_fills)] == early_fills
    assert len(fills) > len(early_fills) > 0

    with Session.begin() as db:  # start again from nothing, in one go
        db.query(LiveFill).delete()
        db.query(LiveCandle).delete()
    update_all()
    assert records(Session) == (candles, fills)


def test_worker_refuses_to_continue_when_the_past_was_changed(market):
    Session, later = market
    update_all()
    with Session.begin() as db:
        db.execute(update(LiveFill).where(LiveFill.number == 0).values(price=LiveFill.price * 1.01))
    before = records(Session)
    for candles in later:
        save(candles)
    with pytest.raises(RecordChanged):
        update_all()
    assert records(Session) == before
