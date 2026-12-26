"""Turns stored candles into lessons: stretches of one coin's history that traders practise on.

Time is split the same way for every coin, because coins move together. If one coin's 2025 were used
for practice, the traders would already know what happened to the others.
"""
from datetime import datetime, timezone
from typing import NamedTuple

import numpy as np

from app.engine.rules import Rules
from app.market_data.binance import INTERVALS
from app.market_data.history import load_history
from app.traders.signals import WARMUP, build_signals
from app.training.replay import Market

DAY = 86_400_000
PRACTICE_ENDS = int(datetime(2023, 3, 1, tzinfo=timezone.utc).timestamp() * 1000)
PICKING_ENDS = int(datetime(2025, 2, 11, tzinfo=timezone.utc).timestamp() * 1000)
SHORTEST_LESSON = 500  # candles, about 12 weeks


class Lessons(NamedTuple):
    """All coins joined end to end in one market. Each row of a table is (first candle, last candle + 1)."""

    market: Market
    time: np.ndarray
    practice: np.ndarray
    picking: np.ndarray
    exam: np.ndarray


def rules_for(interval: str) -> Rules:
    """The live rules, with breaks lasting the same number of hours whatever the candle size."""
    rules, times = Rules(), INTERVALS["4h"] // INTERVALS[interval]
    return rules._replace(cooldown_candles=rules.cooldown_candles * times, pause_candles=rules.pause_candles * times)


def split_at_breaks(time: np.ndarray, opens: np.ndarray, close: np.ndarray) -> list[tuple[int, int]]:
    """Cut where trading stopped for over a week, or the price jumped between candles (a token swap)."""
    jump = opens[1:] / close[:-1]
    breaks = np.flatnonzero((np.diff(time) > 7 * DAY) | (jump > 2) | (jump < 0.5)) + 1
    edges = [0, *breaks.tolist(), len(time)]
    return list(zip(edges[:-1], edges[1:]))


def build_lessons(symbols: tuple[str, ...], interval: str = "4h", practice_ends: int = PRACTICE_ENDS,
                  picking_ends: int = PICKING_ENDS) -> Lessons:
    parts, periods, offset = [], {"practice": [], "picking": [], "exam": []}, 0
    for symbol in symbols:
        coin = load_history((symbol,), interval)
        for a, b in split_at_breaks(coin.time, coin.open[0], coin.close[0]):
            if b - a < WARMUP + SHORTEST_LESSON:
                continue
            time, opens, high, low, close, volume = (column[..., a:b] for column in coin)
            parts.append((time, opens, low, close, build_signals(high, close, volume)))
            limits = [WARMUP, *(max(WARMUP, int(np.searchsorted(time, t))) for t in (practice_ends, picking_ends)), b - a]
            for name, start, end in zip(periods, limits[:-1], limits[1:]):
                if end - start >= SHORTEST_LESSON:
                    periods[name].append((offset + start, offset + end))
            offset += b - a
    columns = list(zip(*parts))
    market = Market(*(np.concatenate(c, axis=1) for c in columns[1:]))
    return Lessons(market, np.concatenate(columns[0]), *(np.array(rows, dtype=np.int64).reshape(-1, 2) for rows in periods.values()))


def random_lessons(periods: np.ndarray, count: int, length: int, random: np.random.Generator) -> np.ndarray:
    """Random stretches. Longer histories are chosen more often, so every candle counts equally."""
    sizes = periods[:, 1] - periods[:, 0]
    chosen = periods[random.choice(len(periods), count, p=sizes / sizes.sum())]
    size = np.minimum(length, chosen[:, 1] - chosen[:, 0])
    start = chosen[:, 0] + (random.random(count) * (chosen[:, 1] - chosen[:, 0] - size + 1)).astype(np.int64)
    return np.stack([start, start + size], axis=1)
