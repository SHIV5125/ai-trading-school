"""Do order blocks, with or without liquidity, beat random price zones? Stops before the exam period.

Run from backend: python -m research.order_blocks --check   (fake markets only, shows no result)
                  python -m research.order_blocks           (the result)
The plan and pass mark are in docs/findings.md. Prices are logarithms, so falling moves are the same code upside down.
"""
import sys

import numpy as np
from numba import njit
from sqlalchemy import select

from app.database.connection import Session
from app.database.tables import Candle
from app.market_data.history import load_history
from app.training.lessons import PICKING_ENDS, PRACTICE_ENDS, split_at_breaks

SWING, BACK, WAIT, HOLD, TARGET = 10, 20, 100, 100, 2.0
ZONES, NEAR, FAR, COST = 50, 250, 750, 0.0015


@njit
def find(opens, high, low, close):
    """Order blocks that a rising break leaves behind: (break candle, top, bottom, took liquidity)."""
    n = len(close)
    known_high, known_low = np.full(n, -1), np.full(n, -1)
    for t in range(n):
        if t:
            known_high[t], known_low[t] = known_high[t - 1], known_low[t - 1]
        s = t - SWING
        if s >= SWING:
            others_high = max(high[s - SWING : s].max(), high[s + 1 : t + 1].max())
            others_low = min(low[s - SWING : s].min(), low[s + 1 : t + 1].min())
            if high[s] > others_high:
                known_high[t] = s
            if low[s] < others_low:
                known_low[t] = s
    out, broken = [], -1
    for t in range(n):
        s = known_high[t]
        if s < 0 or s == broken or close[t] <= high[s]:
            continue
        broken = s
        start = s + 1 + np.argmin(low[s + 1 : t + 1])
        block = start
        while block >= max(start - BACK, 0) and close[block] >= opens[block]:
            block -= 1
        if block < max(start - BACK, 0):
            continue
        top, bottom, swing = high[block], low[start], known_low[start]
        if close[t] > top > bottom:
            out.append((t, top, bottom, swing >= 0 and low[start] < low[swing]))
    return out


@njit
def trade(t, top, bottom, opens, high, low, close):
    """Gain of the trade from candle t on, before costs. Not a number if price never came back."""
    n, goal = len(close), top + TARGET * (top - bottom)
    for i in range(t + 1, min(t + 1 + WAIT, n)):
        if low[i] > top:
            continue
        if opens[i] <= bottom:
            return np.nan
        entry = min(opens[i], top)
        if low[i] <= bottom:
            return bottom - entry
        last = min(i + HOLD, n - 1)
        for j in range(i + 1, last + 1):
            if low[j] <= bottom:
                return min(opens[j], bottom) - entry
            if high[j] >= goal:
                return goal - entry
        return close[last] - entry
    return np.nan


@njit
def measure(opens, high, low, close, seed):
    """One row per finished trade: candle, liquidity, gain, zone height, average result at random zones."""
    np.random.seed(seed)
    n, rows = len(close), []
    total = np.zeros(n + 1)
    total[1:] = np.cumsum(high - low)
    for t, top, bottom, liquid in find(opens, high, low, close):
        gain, height = trade(t, top, bottom, opens, high, low, close), top - bottom
        usual = (total[t + 1] - total[max(t - 23, 0)]) / (t + 1 - max(t - 23, 0))
        if np.isnan(gain) or usual <= 0:
            continue
        results, count = 0.0, 0
        for _ in range(ZONES):
            # Not close by: a random zone just before a known rise would win because of that rise.
            u = t + np.random.randint(NEAR, FAR) * (1 if np.random.random() < 0.5 else -1)
            if u < 24 or u > n - 2:
                continue
            scale = (total[u + 1] - total[u - 23]) / 24 / usual
            if scale <= 0:
                continue
            roof = close[u] - (close[t] - top) * scale
            other = trade(u, roof, roof - height * scale, opens, high, low, close)
            if not np.isnan(other):
                results, count = results + other / (height * scale), count + 1
        if count >= 10:
            rows.append((float(t), 1.0 if liquid else 0.0, gain, height, results / count))
    return rows


def load(interval):
    with Session() as db:
        symbols = db.scalars(select(Candle.symbol).filter_by(interval=interval).distinct().order_by(Candle.symbol)).all()
    parts = []
    for symbol in symbols:
        coin = load_history((symbol,), interval)
        keep = coin.time < PICKING_ENDS
        time, prices = coin.time[keep], [column[0, keep] for column in coin[1:5]]
        for a, b in split_at_breaks(time, prices[0], prices[3]):
            if b - a > 1000:
                parts.append((time[a:b], *(np.log(p[a:b]) for p in prices)))
    return symbols, parts


def coin_flips(part, random):
    """The same candles, each turned upside down at random: as wild as the real market, but nothing can be predicted.
    Shuffling inside a week instead fixes where the week ends, so every rise must be followed by a fall."""
    time, opens, high, low, close = part
    before, turn = np.r_[opens[0], close[:-1]], random.random(len(time)) < 0.5
    o, h, l, c = (p - before for p in (opens, high, low, close))
    o, h, l, c = np.where(turn, -o, o), np.where(turn, -l, h), np.where(turn, -h, l), np.where(turn, -c, c)
    end = opens[0] + np.cumsum(c)
    begin = np.r_[opens[0], end[:-1]]
    return time, begin + o, begin + h, begin + l, end


def trades(parts, seed=0):
    """Both directions of all coins: time, liquidity, gain, height, result at random zones, direction."""
    rows = []
    for k, (time, opens, high, low, close) in enumerate(parts):
        for side, prices in ((1, (opens, high, low, close)), (-1, (-opens, -low, -high, -close))):
            found = np.array(measure(*(np.ascontiguousarray(p) for p in prices), seed * 100_003 + 2 * k + (side < 0))).reshape(-1, 5)
            rows.append(np.column_stack([time[found[:, 0].astype(int)], found[:, 1:], np.full(len(found), side)]))
    return np.concatenate(rows)


def tvalue(time, values):
    months = time.astype("datetime64[ms]").astype("datetime64[M]").astype(int)
    sums = np.bincount(np.unique(months, return_inverse=True)[1], values)
    return sums.sum() / np.sqrt((sums**2).sum())


def judge(rows, gap, planted=0.0, show=""):
    time, _, gain, height, random_result, side = rows.T
    time = time.astype(np.int64)
    better, money = gain / height + planted - random_result - gap, gain + planted * height - 2 * COST
    first = time < PRACTICE_ENDS
    skill = tvalue(time, better) > 3 and better[first].mean() > 0 and better[~first].mean() > 0
    paid = tvalue(time, money) > 2 and money[first].mean() > 0 and money[~first].mean() > 0
    if show:
        print(f"\n{show}: {len(rows)} trades, zone height {np.median(height):.2%} of the price")
        print(f"  against random zones, in risk units: {better.mean():+.3f} (t {tvalue(time, better):+.1f}), practice {better[first].mean():+.3f}, picking {better[~first].mean():+.3f}")
        print(f"  order blocks {np.mean(gain / height):+.3f}, random zones {random_result.mean():+.3f}, order blocks won {np.mean(gain > 0):.1%}")
        for s, name in ((1, "buying"), (-1, "selling")):
            print(f"    {name}: {better[side == s].mean():+.3f} (t {tvalue(time[side == s], better[side == s]):+.1f})")
        print(f"  average trade before costs {gain.mean():+.3%}, after costs {money.mean():+.3%} (t {tvalue(time, money):+.1f}), practice {money[first].mean():+.3%}, picking {money[~first].mean():+.3%}")
        print("  RESULT", "PASS" if skill and paid else "no", f"(better than random: {'yes' if skill else 'no'}, earns after costs: {'yes' if paid else 'no'})")
    return skill, paid


VERSIONS = (("with liquidity", True), ("all order blocks", False))
def pick(rows, liquid):
    return rows[rows[:, 1] > 0] if liquid else rows


def fake_markets(parts, seeds):
    for n in seeds:
        random = np.random.default_rng(n)
        yield trades([coin_flips(p, random) for p in parts], seed=n)


def main(args):
    for interval in [i for i in ("1h", "4h") if i in args] or ("1h", "4h"):
        symbols, parts = load(interval)
        print(f"\n=== {interval}: {len(symbols)} coins, {sum(len(p[0]) for p in parts)} candles", flush=True)
        # What this measurement gives where nothing can be predicted. It is taken off every result.
        fakes = [[(r[:, 2] / r[:, 3] - r[:, 4]).mean() for r in (pick(rows, liquid) for _, liquid in VERSIONS)] for rows in fake_markets(parts, range(1, 41))]
        gaps = np.mean(fakes, axis=0)
        print("  taken off, from 40 fake markets:", dict(zip([name for name, _ in VERSIONS], gaps.round(4).tolist())), flush=True)
        if "--check" not in args:
            rows = trades(parts)
            for (name, liquid), gap in zip(VERSIONS, gaps):
                judge(pick(rows, liquid), gap, show=f"{interval}, {name}")
            continue
        runs, tally = 60, np.zeros((2, 4))
        for rows in fake_markets(parts, range(1001, 1001 + runs)):
            for v, ((_, liquid), gap) in enumerate(zip(VERSIONS, gaps)):
                some = pick(rows, liquid)
                skill, paid = judge(some, gap)
                tally[v] += skill, skill and paid, judge(some, gap, planted=0.05)[0], judge(some, gap, planted=0.1)[0]
        for (name, _), (skill, both, small, big) in zip(VERSIONS, tally):
            print(f"  {interval} fake markets, {name}: {skill:.0f} of {runs} looked better than random, {both:.0f} passed. Planted 0.05 noticed {small / runs:.0%}, 0.1 noticed {big / runs:.0%}")


if __name__ == "__main__":
    main(sys.argv[1:])
