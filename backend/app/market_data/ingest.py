"""Downloads missing candles into the database. Safe to run again at any time.

Run: python -m app.market_data.ingest         the coins traded live
     python -m app.market_data.ingest --all   every coin used for training
     python -m app.market_data.ingest --coins 24 --interval 1h   the first 24 training coins, 1-hour candles
"""
import argparse
import asyncio
from datetime import datetime, timezone

import httpx
from sqlalchemy import func, select, text

from app.config import settings
from app.database.connection import Session
from app.database.tables import Candle
from app.market_data.binance import INTERVALS, MAX_CANDLES, fetch_candles
from app.market_data.coins import TRAINING_SYMBOLS

PARALLEL_REQUESTS = 8
PARALLEL_COINS = 4

# One array per column: far faster than sending rows one by one.
_SAVE = text("""
    INSERT INTO candles (symbol, interval, open_time, open, high, low, close, volume)
    SELECT :symbol, :interval, * FROM unnest(
        CAST(:open_time AS timestamptz[]), CAST(:open AS numeric[]), CAST(:high AS numeric[]),
        CAST(:low AS numeric[]), CAST(:close AS numeric[]), CAST(:volume AS numeric[]))
    ON CONFLICT DO NOTHING
""")


def next_missing(symbol: str, interval: str) -> datetime:
    """When the first candle we do not have yet begins."""
    with Session() as db:
        last = db.scalar(select(func.max(Candle.open_time)).filter_by(symbol=symbol, interval=interval))
    return last + INTERVALS[interval] if last else settings.history_start


def save(candles: list[dict]) -> int:
    """Store candles of one coin, skipping ones already saved. Returns how many were new."""
    if not candles:
        return 0
    columns = {name: [str(c[name]) for c in candles] for name in ("open_time", "open", "high", "low", "close", "volume")}
    with Session.begin() as db:
        return db.execute(_SAVE, {"symbol": candles[0]["symbol"], "interval": candles[0]["interval"], **columns}).rowcount


async def ingest(client: httpx.AsyncClient, symbol: str, interval: str) -> int:
    page = INTERVALS[interval] * MAX_CANDLES
    start, now, starts = next_missing(symbol, interval), datetime.now(timezone.utc), []
    while start < now:
        starts.append(start)
        start += page
    pages = await asyncio.gather(*(fetch_candles(client, symbol, interval, s) for s in starts))
    # Saved in one transaction, so stopping halfway never leaves a hole.
    return save([candle for candles in pages for candle in candles])


async def main(symbols: tuple[str, ...], interval: str = settings.interval) -> None:
    turn = asyncio.Semaphore(PARALLEL_COINS)
    async with httpx.AsyncClient(timeout=30, limits=httpx.Limits(max_connections=PARALLEL_REQUESTS)) as client:

        async def one(symbol: str) -> None:
            async with turn:
                print(f"{symbol}: {await ingest(client, symbol, interval)} new candles", flush=True)

        await asyncio.gather(*map(one, symbols))


if __name__ == "__main__":
    options = argparse.ArgumentParser()
    options.add_argument("--all", action="store_true")
    options.add_argument("--coins", type=int)
    options.add_argument("--interval", choices=INTERVALS, default=settings.interval)
    chosen = options.parse_args()
    training = TRAINING_SYMBOLS[: chosen.coins] if chosen.all or chosen.coins else settings.symbols
    asyncio.run(main(training, chosen.interval))
