import asyncio
from datetime import datetime, timedelta, timezone
from decimal import Decimal

import httpx
import pytest

from app.market_data.binance import fetch_candles, parse_closed, to_ms

START = datetime(2026, 1, 1, tzinfo=timezone.utc)
FOUR_HOURS = timedelta(hours=4)


def row(open_time):
    return [to_ms(open_time), "100.10", "110.5", "90.00000001", "105", "12.5", to_ms(open_time + FOUR_HOURS) - 1]


def test_unfinished_candle_is_dropped():
    rows = [row(START), row(START + FOUR_HOURS)]
    candles = parse_closed(rows, "BTCUSDT", "4h", now=START + FOUR_HOURS * 1.5)
    assert [c["open_time"] for c in candles] == [START]


def test_candle_counts_as_finished_only_after_its_close_time():
    close = START + FOUR_HOURS - timedelta(milliseconds=1)
    assert parse_closed([row(START)], "BTCUSDT", "4h", now=close) == []
    assert len(parse_closed([row(START)], "BTCUSDT", "4h", now=START + FOUR_HOURS)) == 1


def test_prices_keep_exact_decimals():
    candle = parse_closed([row(START)], "BTCUSDT", "4h", now=START + FOUR_HOURS)[0]
    assert candle["low"] == Decimal("90.00000001")


def fetch_with_replies(monkeypatch, replies):
    """Fetch while Binance gives these replies in turn. Returns (candles, seconds waited each time)."""
    waits, replies = [], iter(replies)

    async def fake_sleep(seconds):
        waits.append(seconds)

    def answer(request):
        reply = next(replies)
        if isinstance(reply, Exception):
            raise reply
        return reply

    async def run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(answer)) as client:
            return await fetch_candles(client, "BTCUSDT", "4h", START)

    monkeypatch.setattr("app.market_data.binance.asyncio.sleep", fake_sleep)
    return asyncio.run(run()), waits


def test_retries_after_network_drop_and_server_error(monkeypatch):
    replies = [httpx.ConnectError("dns"), httpx.Response(503), httpx.Response(200, json=[row(START)])]
    candles, waits = fetch_with_replies(monkeypatch, replies)
    assert len(candles) == 1
    assert waits == [1, 2]


def test_waits_as_long_as_binance_asks(monkeypatch):
    replies = [httpx.Response(429, headers={"Retry-After": "30"}), httpx.Response(200, json=[row(START)])]
    assert fetch_with_replies(monkeypatch, replies)[1] == [30]


def test_gives_up_with_the_real_error(monkeypatch):
    with pytest.raises(httpx.ConnectError):
        fetch_with_replies(monkeypatch, [httpx.ConnectError("dns")] * 5)


def test_does_not_retry_a_bad_request_or_a_ban(monkeypatch):
    for status in (400, 418):
        with pytest.raises(httpx.HTTPStatusError):
            fetch_with_replies(monkeypatch, [httpx.Response(status)])


def test_fetch_asks_binance_for_the_right_candles():
    seen = {}

    def answer(request):
        seen.update(request.url.params)
        return httpx.Response(200, json=[row(START)])

    async def run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(answer)) as client:
            return await fetch_candles(client, "ETHUSDT", "4h", START)

    assert len(asyncio.run(run())) == 1
    assert seen == {"symbol": "ETHUSDT", "interval": "4h", "startTime": str(to_ms(START)),
                    "endTime": str(to_ms(START + FOUR_HOURS * 1000) - 1), "limit": "1000"}


def test_a_clock_that_runs_fast_does_not_finish_a_candle_early():
    from email.utils import format_datetime

    from app.market_data.binance import right_now

    real = datetime.now(timezone.utc) - timedelta(minutes=10)  # Binance says it is ten minutes earlier
    assert abs(right_now(httpx.Response(200, headers={"date": format_datetime(real, usegmt=True)})) - real) < timedelta(seconds=2)
    assert abs(right_now(httpx.Response(200)) - datetime.now(timezone.utc)) < timedelta(seconds=2)
