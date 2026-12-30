"""Reads candles from Binance's free public API. No account or key needed."""
import asyncio
import os
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from email.utils import parsedate_to_datetime

import httpx

BASE_URL = os.environ.get("BINANCE_URL", "https://api.binance.com")  # GitHub uses the public data-only address
MAX_CANDLES = 1000
RETRY_DELAYS = (1, 2, 4, 8)  # seconds
INTERVALS = {"4h": timedelta(hours=4), "1h": timedelta(hours=1)}  # live trading uses 4h; training can use either


def to_ms(moment: datetime) -> int:
    return int(moment.timestamp() * 1000)


def parse_closed(rows: list[list], symbol: str, interval: str, now: datetime) -> list[dict]:
    """Turn Binance rows into candles, dropping any candle that has not finished."""
    return [
        {
            "symbol": symbol,
            "interval": interval,
            "open_time": datetime.fromtimestamp(row[0] / 1000, timezone.utc),
            "open": Decimal(row[1]),
            "high": Decimal(row[2]),
            "low": Decimal(row[3]),
            "close": Decimal(row[4]),
            "volume": Decimal(row[5]),
        }
        for row in rows
        if row[6] < to_ms(now)
    ]


async def get_with_retry(client: httpx.AsyncClient, url: str, params: dict) -> httpx.Response:
    """GET that survives short network drops, server errors and "slow down" replies (429)."""
    for delay in (*RETRY_DELAYS, None):
        try:
            response = await client.get(url, params=params)
        except httpx.TransportError:
            if delay is None:
                raise
        else:
            temporary = response.status_code == 429 or response.status_code >= 500
            if delay is None or not temporary:
                response.raise_for_status()
                return response
            delay = max(delay, int(response.headers.get("Retry-After", 0)))
        await asyncio.sleep(delay)
    raise AssertionError("unreachable")


def right_now(response: httpx.Response) -> datetime:
    """The earlier of this computer's clock and Binance's: with a clock that runs fast, an unfinished candle would be saved for good."""
    here, there = datetime.now(timezone.utc), response.headers.get("date")
    return min(here, parsedate_to_datetime(there) + timedelta(seconds=1)) if there else here


async def fetch_candles(client: httpx.AsyncClient, symbol: str, interval: str, start: datetime) -> list[dict]:
    """The finished candles among the 1,000 that begin at `start`."""
    response = await get_with_retry(
        client,
        f"{BASE_URL}/api/v3/klines",
        {"symbol": symbol, "interval": interval, "startTime": to_ms(start),
         "endTime": to_ms(start + INTERVALS[interval] * MAX_CANDLES) - 1, "limit": MAX_CANDLES},
    )
    return parse_closed(response.json(), symbol, interval, right_now(response))
