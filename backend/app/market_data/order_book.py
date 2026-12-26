"""Records who is waiting to buy and sell. Binance gives no free history of this, so missed time is lost for good.

The worker runs this beside trading. No trader uses it yet: it is collected to be tested once there are months of it.
"""
import asyncio
import logging
from datetime import datetime, timedelta, timezone

import httpx
from sqlalchemy import insert

from app.database.connection import Session
from app.database.tables import OrderBook
from app.market_data.binance import BASE_URL, get_with_retry

log = logging.getLogger("order book")
# The 20 of our training coins with the most dollars traded over the 30 days before 27 December 2026.
# Keep this list as it is: swapping coins would leave holes in the record.
COINS = (
    "BTCUSDT", "ETHUSDT", "ZECUSDT", "XRPUSDT", "BNBUSDT", "DOGEUSDT", "TRXUSDT",
    "LTCUSDT", "ADAUSDT", "LINKUSDT", "ALGOUSDT", "XLMUSDT", "HBARUSDT", "FETUSDT",
    "BCHUSDT", "DASHUSDT", "ETCUSDT", "ATOMUSDT", "KAVAUSDT", "STXUSDT",
)
EVERY = timedelta(minutes=5)
LEVELS = 1000  # waiting prices per side
DISTANCES = (0.1, 0.25, 0.5, 1, 2, 5)  # percent away from the middle price


def waiting(levels: list[list[str]], middle: float) -> dict[str, float | None]:
    """Dollars waiting within each distance. None where the answer from Binance stops before that distance."""
    prices = [(round(abs(float(price) / middle - 1) * 100, 6), float(price) * float(quantity)) for price, quantity in levels]
    complete = len(levels) < LEVELS  # fewer than asked for means we saw everything
    return {str(d): round(sum(dollars for away, dollars in prices if away <= d), 2) if complete or prices[-1][0] >= d else None
            for d in DISTANCES}


def summarise(symbol: str, book: dict, taken_at: datetime) -> dict:
    bid, ask = float(book["bids"][0][0]), float(book["asks"][0][0])
    middle = (bid + ask) / 2
    return {"symbol": symbol, "taken_at": taken_at, "bid": bid, "ask": ask,
            "buyers": waiting(book["bids"], middle), "sellers": waiting(book["asks"], middle)}


async def snapshot(client: httpx.AsyncClient) -> int:
    """Save one row per coin. A coin that fails is skipped, so it cannot cost us the others."""
    async def one(symbol: str) -> dict:
        reply = await get_with_retry(client, f"{BASE_URL}/api/v3/depth", {"symbol": symbol, "limit": LEVELS})
        return summarise(symbol, reply.json(), datetime.now(timezone.utc))

    found = await asyncio.gather(*map(one, COINS), return_exceptions=True)
    rows = [r for r in found if isinstance(r, dict)]
    failed = [f"{symbol} ({r!r})" for symbol, r in zip(COINS, found) if not isinstance(r, dict)]
    if failed:
        log.warning("Missed %s of %s coins, first: %s", len(failed), len(COINS), failed[0])
    if rows:
        await asyncio.to_thread(save, rows)
    return len(rows)


def save(rows: list[dict]) -> None:
    with Session.begin() as db:
        db.execute(insert(OrderBook), rows)


async def work() -> None:
    log.info("Recording %s order books every %s minutes", len(COINS), EVERY // timedelta(minutes=1))
    async with httpx.AsyncClient(timeout=20, limits=httpx.Limits(max_connections=4)) as client:
        while True:
            try:
                await snapshot(client)
            except Exception as error:
                log.warning("Snapshot failed: %r", error)
            seconds = EVERY.total_seconds()
            await asyncio.sleep(seconds - datetime.now(timezone.utc).timestamp() % seconds)
