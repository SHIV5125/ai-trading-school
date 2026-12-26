"""Loads stored candles as arrays for training and live trading."""
from typing import NamedTuple

import numpy as np
from sqlalchemy import Float, cast, func, select

from app.config import settings
from app.database.connection import Session
from app.database.tables import Candle


class History(NamedTuple):
    """Only moments when every coin has a candle. Prices are (coins, candles)."""

    time: np.ndarray  # candle open time, milliseconds UTC
    open: np.ndarray
    high: np.ndarray
    low: np.ndarray
    close: np.ndarray
    volume: np.ndarray


def load_history(symbols: tuple[str, ...] = settings.symbols, interval: str = settings.interval) -> History:
    per_coin = []
    with Session() as db:
        for symbol in symbols:
            values = (cast(c, Float(53)) for c in (Candle.open, Candle.high, Candle.low, Candle.close, Candle.volume))
            rows = db.execute(
                select(cast(func.extract("epoch", Candle.open_time) * 1000, Float(53)), *values)
                .filter_by(symbol=symbol, interval=interval)
                .order_by(Candle.open_time)
            ).all()
            if not rows:
                raise ValueError(f"No {interval} candles stored for {symbol}. Run: python -m app.market_data.ingest")
            per_coin.append(np.array(rows, dtype=float))
    time = per_coin[0][:, 0]
    for coin in per_coin[1:]:
        time = np.intersect1d(time, coin[:, 0])
    table = np.stack([coin[np.isin(coin[:, 0], time)] for coin in per_coin])
    return History(time.astype(np.int64), *(np.ascontiguousarray(table[:, :, k]) for k in range(1, 6)))
