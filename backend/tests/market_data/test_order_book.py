import asyncio
from datetime import datetime, timezone

import httpx
from sqlalchemy import select

from app.database.tables import OrderBook
from app.market_data import order_book

NOW = datetime(2026, 12, 27, tzinfo=timezone.utc)


def test_dollars_are_added_up_by_distance():
    book = {"bids": [["99.95", "1"], ["99", "2"]], "asks": [["100.05", "3"], ["104", "1"]]}
    row = order_book.summarise("BTCUSDT", book, NOW)
    assert (row["bid"], row["ask"]) == (99.95, 100.05)
    assert row["buyers"] == {"0.1": 99.95, "0.25": 99.95, "0.5": 99.95, "1": 297.95, "2": 297.95, "5": 297.95}
    assert row["sellers"]["2"] == 300.15 and row["sellers"]["5"] == 404.15


def test_a_distance_we_could_not_see_is_unknown_not_small():
    levels = [[str(100 - i * 0.0005), "1"] for i in range(order_book.LEVELS)]  # reaches just under 0.5%
    found = order_book.waiting(levels, 100)
    assert found["0.25"] > 0 and found["0.5"] is None and found["5"] is None


def test_one_failing_coin_does_not_lose_the_others(empty_database, monkeypatch):
    def reply(request):
        if request.url.params["symbol"] == "BADUSDT":
            return httpx.Response(400)
        return httpx.Response(200, json={"bids": [["99", "1"]], "asks": [["101", "1"]]})

    async def run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(reply)) as client:
            return await order_book.snapshot(client)

    monkeypatch.setattr(order_book, "COINS", ("BTCUSDT", "BADUSDT", "ETHUSDT"))
    assert asyncio.run(run()) == 2
    with empty_database() as db:
        assert set(db.scalars(select(OrderBook.symbol))) == {"BTCUSDT", "ETHUSDT"}
