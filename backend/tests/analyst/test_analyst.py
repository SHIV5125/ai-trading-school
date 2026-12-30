from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import numpy as np
import pytest
from pydantic import ValidationError
from sqlalchemy import select

from app.analyst import desk
from app.analyst.model import Reply
from app.analyst.news import parse_feed, recent_stories, save_stories
from app.database.tables import LiveCandle, LiveDecision, LiveFill, LiveTrader
from app.live.hire import forming_candle, hire_analysts
from app.live.paper_trader import RecordChanged, update_all
from app.market_data.ingest import save

NOW = datetime.now(timezone.utc)
FORMING, FOUR_HOURS = forming_candle(NOW), timedelta(hours=4)
WAIT = {"action": "wait", "percent": 0}
FEED = b"""<?xml version="1.0"?><rss><channel>
<item><title>Rates &amp;amp; Bitcoin</title><link>https://a.example/1</link><pubDate>Thu, 01 Jan 2026 10:00:00 GMT</pubDate>
<description><![CDATA[<p>Big <b>news</b></p>]]></description></item>
<item><title>From the future</title><link>https://a.example/2</link><pubDate>Thu, 01 Jan 2099 10:00:00 GMT</pubDate></item>
<item><title>Bad link</title><link>javascript:alert(1)</link></item>
<item><title>No date</title><link>https://a.example/3</link></item></channel></rss>"""


def candles(symbol, count=400, last=FORMING - FOUR_HOURS):
    price = 100 * np.exp(np.cumsum(np.random.default_rng(len(symbol)).normal(0, 0.003, count)))
    return [{"symbol": symbol, "interval": "4h", "open_time": last - FOUR_HOURS * (count - 1 - i), "open": f"{p:.8f}", "high": f"{p * 1.01:.8f}",
             "low": f"{p * 0.99:.8f}", "close": f"{p:.8f}", "volume": "5"} for i, p in enumerate(price)]


def test_feed_is_cleaned_and_dates_are_never_in_the_future():
    stories = parse_feed("A", FEED, NOW)
    assert [s["title"] for s in stories] == ["Rates & Bitcoin", "From the future", "No date"]
    assert stories[0]["summary"] == "Big news" and stories[0]["published_at"] == datetime(2026, 1, 1, 10, tzinfo=timezone.utc)
    assert stories[1]["published_at"] == stories[2]["published_at"] == NOW


def test_the_same_story_is_stored_once(empty_database):
    stories = parse_feed("A", FEED, NOW)
    assert (save_stories(stories), save_stories(stories)) == (3, 0)
    assert {s.title for s in recent_stories(NOW)} == {"From the future", "No date"}  # the other one is old


def test_model_cannot_choose_outside_the_form():
    good = {"reason": "x", "BTCUSDT": {"action": "buy", "percent": 50}, "ETHUSDT": WAIT}
    Reply.model_validate(good)
    for bad in ({"action": "buy", "percent": 51}, {"action": "short", "percent": 1}):
        with pytest.raises(ValidationError):
            Reply.model_validate({**good, "BTCUSDT": bad})


async def shown_to_analysts(monkeypatch):
    prompts = []

    async def ask(model, instructions, situation):
        prompts.append(situation)
        return Reply(reason="Because.", BTCUSDT={"action": "buy", "percent": 25}, ETHUSDT=WAIT)

    async def nothing():
        return 0

    async def ticker(client, url, params):
        return SimpleNamespace(json=lambda: [{"symbol": "BTCUSDT", "price": "110"}, {"symbol": "ETHUSDT", "price": "90"}])

    monkeypatch.setattr(desk, "ask", ask)
    monkeypatch.setattr(desk, "collect_news", nothing)
    monkeypatch.setattr(desk, "get_with_retry", ticker)
    await desk.decide(FORMING, desk.undecided(FORMING))
    return prompts


def test_one_unreadable_answer_does_not_stop_the_others(empty_database, monkeypatch):
    import asyncio

    for symbol in ("BTCUSDT", "ETHUSDT"):
        save(candles(symbol))
    hire_analysts("test-model")
    first, second = desk.undecided(FORMING)
    real = desk.decide_one

    async def broken(trader, *facts):
        if trader.id == first.id:
            raise ValueError("unreadable")
        await real(trader, *facts)

    monkeypatch.setattr(desk, "decide_one", broken)
    with pytest.raises(RuntimeError, match=first.name):  # so that it is asked again
        asyncio.run(shown_to_analysts(monkeypatch))
    assert [t.id for t in desk.undecided(FORMING)] == [first.id]


def test_analysts_see_the_same_except_for_news(empty_database, monkeypatch):
    import asyncio

    for symbol in ("BTCUSDT", "ETHUSDT"):
        save(candles(symbol))
    save_stories(parse_feed("A", FEED, NOW))
    hire_analysts("test-model")
    with_news, without = asyncio.run(shown_to_analysts(monkeypatch))
    assert with_news.startswith(without) and "From the future" in with_news and "News" not in without
    assert desk.undecided(FORMING) == []
    with empty_database() as db:
        first, second = db.scalars(select(LiveDecision).order_by(LiveDecision.trader_id))
        assert len(first.story_ids) == 2 and second.story_ids == [] and first.choices["BTCUSDT"] == {"action": "buy", "percent": 25}


def test_a_late_decision_does_not_count(empty_database):
    hire_analysts("test-model")
    reply = Reply(reason="Late.", BTCUSDT=WAIT, ETHUSDT=WAIT)
    assert desk.save_decision(1, FORMING - FOUR_HOURS, reply, [], "") is False
    with empty_database() as db:
        assert db.scalars(select(LiveDecision)).all() == []


def test_decisions_are_filled_at_the_next_open_and_cannot_be_changed_later(empty_database):
    prices = {s: candles(s) for s in ("BTCUSDT", "ETHUSDT")}
    for rows in prices.values():
        save(rows[:-1])
    start = prices["BTCUSDT"][-10]["open_time"]
    with empty_database.begin() as db:
        db.add(LiveTrader(id=1, name="ai", analyst={"model": "m", "reads_news": True}, first_candle=start))
        db.flush()
        for n, action, percent in ((2, "buy", 25), (5, "sell", 0)):
            db.add(LiveDecision(trader_id=1, candle=start + n * FOUR_HOURS, choices={"BTCUSDT": {"action": action, "percent": percent}, "ETHUSDT": WAIT},
                                reason="r", story_ids=[], prompt="p"))
    update_all()
    with empty_database() as db:
        buy, sell = db.scalars(select(LiveFill).order_by(LiveFill.number))
        assert (buy.candle, sell.candle) == (start + 3 * FOUR_HOURS, start + 6 * FOUR_HOURS)
        assert buy.price == pytest.approx(float(prices["BTCUSDT"][-7]["open"])) and buy.cash_change == pytest.approx(-2500)
        assert len(db.scalars(select(LiveCandle)).all()) == 9
    with empty_database.begin() as db:
        db.get(LiveDecision, (1, start + 2 * FOUR_HOURS)).choices = {"BTCUSDT": {"action": "buy", "percent": 50}, "ETHUSDT": WAIT}
    for rows in prices.values():
        save(rows)
    with pytest.raises(RecordChanged):
        update_all()


def test_finished_trades_are_shown_so_the_analyst_can_learn():
    fills = [SimpleNamespace(symbol="BTCUSDT", quantity=1, cash_change=-1000, reason="trader_buy"),
             SimpleNamespace(symbol="BTCUSDT", quantity=-1, cash_change=920, reason="stop_loss")]
    text = desk.describe_account(None, fills, {})
    assert "Bitcoin -8.0% (automatic stop)" in text and "only cash" in text
