"""This PC was off for a day or for weeks: catching up in one go must give the same record as never being off."""
import asyncio
import json
from datetime import datetime, timedelta, timezone

import httpx
import numpy as np
import pytest
from sqlalchemy import func, select

from app.analyst import cloud
from app.database.tables import Brain, Candle, LiveCandle, LiveDecision, LiveTrader
from app.live import worker
from app.live.hire import forming_candle
from app.market_data.binance import to_ms
from app.traders.brain import WEIGHTS
from tests.live.test_with_database import records

FOUR_HOURS, BEFORE, GAP, PAGE = timedelta(hours=4), 250, 200, 90  # candles. The gap needs three pages of the pretend Binance
FIRST = forming_candle(datetime.now(timezone.utc)) - (BEFORE + GAP) * FOUR_HOURS
WAIT = {"action": "wait", "percent": 0}


def at(number: int) -> datetime:
    return FIRST + number * FOUR_HOURS


@pytest.fixture
def world(empty_database, monkeypatch, tmp_path):
    """A pretend Binance and a pretend branch with decisions, both known up to the candle `world["closed"]`. Every fifth round is missing."""
    random, prices, state = np.random.default_rng(5), {}, {"closed": BEFORE, "offline": False}
    for symbol in ("BTCUSDT", "ETHUSDT"):
        close = 100 * np.exp(np.cumsum(random.normal(0, 0.02, BEFORE + GAP)))
        opens = np.concatenate([close[:1], close[:-1]])
        prices[symbol] = [[to_ms(at(i)), f"{o:.8f}", f"{max(o, c) * 1.01:.8f}", f"{min(o, c) * 0.99:.8f}", f"{c:.8f}", "5", to_ms(at(i + 1)) - 1]
                          for i, (o, c) in enumerate(zip(opens, close))]

    def binance(request):
        if state["offline"]:
            raise httpx.ConnectError("no internet")
        ask = request.url.params
        rows = [r for r in prices[ask["symbol"]][:state["closed"]] if int(ask["startTime"]) <= r[0] <= int(ask["endTime"])]
        return httpx.Response(200, json=rows[:int(ask["limit"])])

    rounds = {}
    for number in range(BEFORE - 20, BEFORE + GAP):
        if random.random() < 0.2:
            continue
        choice = lambda: [WAIT, {"action": "buy", "percent": int(random.integers(1, 35))}, {"action": "sell", "percent": 0}][random.integers(3)]
        rounds[number] = {"candle": at(number).isoformat(), "locked": "", "traders": {
            str(i): {"name": "ai", "decided_at": (at(number + 1) - timedelta(minutes=9)).isoformat(), "choices": {"BTCUSDT": choice(), "ETHUSDT": choice()}}
            for i in (2, 3) if random.random() < 0.9}}

    def refresh_copy():
        for number, published in rounds.items():
            if number < state["closed"] and not (file := cloud.round_file(tmp_path, at(number))).exists():
                cloud.write(file, published)

    client = httpx.AsyncClient
    monkeypatch.setattr(worker.httpx, "AsyncClient", lambda **_: client(transport=httpx.MockTransport(binance)))
    monkeypatch.setattr("app.market_data.binance.RETRY_DELAYS", (0,))
    monkeypatch.setattr("app.market_data.binance.MAX_CANDLES", PAGE)
    monkeypatch.setattr("app.market_data.ingest.MAX_CANDLES", PAGE)
    monkeypatch.setattr(worker.settings, "history_start", FIRST)
    monkeypatch.setattr(cloud, "refresh_copy", refresh_copy)
    monkeypatch.setattr(cloud, "COPY", tmp_path)
    monkeypatch.setattr(cloud, "PRIVATE_KEY", tmp_path / "missing")
    monkeypatch.setattr(cloud, "now", lambda: at(state["closed"]) + timedelta(seconds=5))
    with empty_database.begin() as db:
        weights = np.random.default_rng(3).normal(0, 0.7, WEIGHTS).tolist()
        db.add(Brain(id=1, name="b", members=[{"style": "allround", "weights": weights}], settings={}, exam={}))
        db.flush()
        db.add(LiveTrader(id=1, name="brain", brain_id=1, first_candle=at(BEFORE - 20)))
        for i in (2, 3):
            db.add(LiveTrader(id=i, name=f"ai {i}", analyst={"model": "m", "reads_news": False}, first_candle=at(BEFORE - 20)))
    return empty_database, state, rounds


def all_records(Session):
    with Session() as db:
        decided = db.execute(select(LiveDecision.trader_id, LiveDecision.candle).order_by(LiveDecision.trader_id, LiveDecision.candle)).all()
    candles, fills = records(Session)
    return sorted(candles, key=str), sorted(fills, key=str), decided


def forget_everything(Session):
    with Session.begin() as db:
        for table in ("live_fills", "live_candles", "live_decisions", "candles"):
            db.connection().exec_driver_sql(f"DELETE FROM {table}")


def test_a_long_gap_gives_the_same_record_as_never_being_off(world):
    Session, state, rounds = world
    asyncio.run(worker.catch_up())
    state["closed"] = BEFORE + GAP
    asyncio.run(worker.catch_up())  # everything at once
    with Session() as db:
        assert db.scalar(select(func.count()).select_from(Candle)) == 2 * (BEFORE + GAP)
        assert db.scalar(select(func.count()).select_from(LiveCandle)) == 3 * (GAP + 20)
        assert db.scalar(select(func.count()).select_from(LiveDecision)) == sum(len(r["traders"]) for r in rounds.values())
    in_one_go = all_records(Session)

    forget_everything(Session)
    for closed in (BEFORE, *range(BEFORE + 1, BEFORE + 13), BEFORE + 42, BEFORE + GAP - 1, BEFORE + GAP):  # every candle, then days and weeks
        state["closed"] = closed
        asyncio.run(worker.catch_up())
    assert all_records(Session) == in_one_go


def test_signing_in_without_internet_only_waits(world, monkeypatch):
    Session, state, _ = world
    state["offline"], tries = True, []

    async def sleep(seconds):
        tries.extend([1] * (seconds > 0))  # 0 is the short pause between two questions to Binance
        state["offline"] = len(tries) < 3
        if len(tries) > 3:
            raise worker.RecordChanged  # the only error that ends the loop

    monkeypatch.setattr(worker.asyncio, "sleep", sleep)
    with pytest.raises(worker.RecordChanged):
        asyncio.run(worker.work(once=False))
    with Session() as db:
        assert db.scalar(select(func.count()).select_from(LiveCandle)) == 3 * 20
