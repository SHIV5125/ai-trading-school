"""Buying a coin right after a panic fall, when others are forced to sell. Plan and marks: docs/findings.md, "Buying in a panic".

Run from backend: python -m research.panic --data | --check | (nothing: stage 1)
Needs data/hourly (research/hourly_futures.py) and data/daily_futures.npz (fees between buyers and sellers).
"""
import sys
from functools import lru_cache
from typing import NamedTuple

import numpy as np

from research import all_futures, hourly_futures
from research.hourly_futures import HOURS, START
from research.toolkit import DAYS, FIRST

BEGIN = (int(np.datetime64("2021-01-01", "D").astype(int)) - START) * 24
FALL, USUAL, HOLD = 4, 720, 24  # hours: the fall, what is usual before it, how long the coin is held
DEPTH, LEAST_FALL, RUSH, LEAST_TRADING = 6.0, 0.05, 5.0, 1e7  # times the usual swing; at least 5%; times the usual trading; dollars a day
STAKE, MOST = 0.05, 20
COST = {"buy": 0.003, "sell": 0.0015, "against bitcoin, each way": 0.0007}  # buying in a panic costs double
GUESSERS = 500


class World(NamedTuple):
    names: np.ndarray
    open: np.ndarray  # coins x hours
    close: np.ndarray  # after the last hour of a coin: its last price
    fall: np.ndarray  # change over the last 4 hours, minus that of the middle coin
    depth: np.ndarray  # the same, in usual swings
    rush: np.ndarray  # trading in these hours, in times of the usual
    can: np.ndarray
    fees: np.ndarray  # coins x days, what buyers pay


def total(values: np.ndarray, n: int) -> np.ndarray:
    """Sum of the last n values of every row, NaN counts as 0."""
    c = np.cumsum(np.nan_to_num(values), axis=1, dtype=np.float64)
    out = np.zeros_like(c)
    out[:, n:] = c[:, n:] - c[:, :-n]
    return out


def later(values: np.ndarray, n: int) -> np.ndarray:
    out = np.zeros_like(values)
    out[:, n:] = values[:, :-n]
    return out


def signs(close: np.ndarray, dollars: np.ndarray) -> tuple[np.ndarray, ...]:
    """fall, depth, rush and whether the coin can be traded, all known at the end of each hour."""
    fall = np.full(close.shape, np.nan, np.float32)
    fall[:, FALL:] = np.log(close[:, FALL:] / close[:, :-FALL])
    for a in range(0, close.shape[1], 2000):
        part = fall[:, a : a + 2000]
        seen = np.isfinite(part).any(1)
        if seen.any():
            with np.errstate(all="ignore"):
                part -= np.nan_to_num(np.nanmedian(part[seen], axis=0))
    depth, rush, can = np.full(close.shape, np.nan, np.float32), np.full(close.shape, np.nan, np.float32), np.zeros(close.shape, bool)
    for a in range(0, len(close), 40):  # a few coins at a time, for the memory
        f, d = fall[a : a + 40], dollars[a : a + 40]
        many = later(total(np.isfinite(f), USUAL), FALL)  # the usual ends before the fall begins
        swing = np.sqrt(later(total(np.square(f, dtype=np.float64), USUAL), FALL) / np.maximum(many, 1))
        usual = later(total(d, USUAL), FALL) / USUAL
        with np.errstate(all="ignore"):
            depth[a : a + 40], rush[a : a + 40] = f / swing, total(d, FALL) / FALL / usual
        can[a : a + 40] = (many >= USUAL * 0.95) & (usual * 24 >= LEAST_TRADING)
    return fall, depth, rush, can


@lru_cache(1)
def load() -> World:
    h = hourly_futures.load()
    skip = BEGIN - USUAL - 2 * FALL  # what is needed before the first hour
    open_, close, dollars = (np.array(h[f][:, skip:]) for f in ("open", "close", "dollars"))
    open_[~(dollars > 0)] = close[~(dollars > 0)] = np.nan  # a frozen price, mostly after the end of a contract. Nobody can trade there
    ever = np.isfinite(close).any(1)
    open_, close, dollars = open_[ever], close[ever], dollars[ever]
    fall, depth, rush, can = signs(close, dollars)
    last = np.maximum.accumulate(np.where(np.isfinite(close), np.arange(close.shape[1]), 0), axis=1)
    close = np.take_along_axis(close, last, axis=1)
    return World(h["names"][ever], open_, close, fall, depth, rush, can, np.nan_to_num(np.load(all_futures.FILE)["fees"][ever]))


def first_hour() -> int:
    """Column of 1 January 2021 in the tables of load()."""
    return USUAL + 2 * FALL


def panics(w: World, begin: int) -> np.ndarray:
    """(coin, hour) of every purchase, in the order of time. Known at the end of that hour, bought at the next open."""
    hit = w.can & (w.fall <= -LEAST_FALL) & (w.depth <= -DEPTH) & (w.rush >= RUSH)
    hit[:, :begin] = hit[:, -HOLD - 2 :] = False
    hit[:, :-1] &= np.isfinite(w.open[:, 1:])
    hit[w.names == "BTCUSDT"] = False
    hours, coins = np.nonzero(hit.T)
    order = np.lexsort((w.fall[coins, hours], hours))  # in the same hour the deepest fall first
    free, held, out = np.zeros(len(w.names)), [], []
    for k, t in zip(coins[order], hours[order]):
        held = [e for e in held if e > t]
        if free[k] <= t and len(held) < MOST:
            out.append((k, t))
            held.append(t + 1 + HOLD)
            free[k] = t + 1 + HOLD  # never twice at the same time
    return np.array(out, dtype=int).reshape(-1, 2)


def paths(w: World, trades: np.ndarray, twice: float = 1.0, lift: float = 0.0) -> np.ndarray:
    """What every trade has earned after each of its hours, as a share of its stake (trades x HOLD), bitcoin sold against it."""
    k, t = trades.T
    hour = t[:, None] + 1 + np.arange(HOLD)
    b = int(np.flatnonzero(w.names == "BTCUSDT")[0])
    mine, other = w.close[k[:, None], hour] / w.open[k, t + 1][:, None] - 1, w.close[b, hour] / w.open[b, t + 1][:, None] - 1
    day = (hour + BEGIN - USUAL - 2 * FALL) // 24 + START - FIRST
    fees = np.cumsum((w.fees[k[:, None], np.minimum(day, DAYS - 1)] - w.fees[b, np.minimum(day, DAYS - 1)]) / 24, axis=1)
    cost = twice * (COST["buy"] + COST["sell"] * (1 + mine[:, -1:]) + COST["against bitcoin, each way"] * (2 + other[:, -1:]))
    return mine - other - fees - cost + lift


def account(w: World, trades: np.ndarray, earned: np.ndarray) -> np.ndarray:
    """Profit of every hour, as a share of the money. Every stake is 5% of the money at the start, profits are not invested again."""
    hours = np.zeros(w.close.shape[1] + HOLD + 1)
    step = np.diff(np.c_[np.zeros(len(earned)), earned], axis=1) * STAKE
    np.add.at(hours, trades[:, 1][:, None] + 1 + np.arange(HOLD), step)
    since = hours[first_hour() :]
    return since[: len(since) // 24 * 24]


def days_of(trades: np.ndarray) -> np.ndarray:
    return (trades[:, 1] - first_hour()) // 24


def strength(values: np.ndarray, days: np.ndarray) -> float:
    """t of the mean, trades of one day count together."""
    sums = np.bincount(days, values - 0)
    sums = sums[np.bincount(days) > 0]
    return float(sums.mean() / sums.std(ddof=1) * len(sums) ** 0.5)


def judge(w: World, trades: np.ndarray, lift: float = 0.0) -> tuple[dict[str, bool], str]:
    earned = paths(w, trades, lift=lift)
    end, days = earned[:, -1], days_of(trades)
    hourly = account(w, trades, earned)
    daily = hourly.reshape(-1, 24).sum(1)
    names = (np.arange(len(daily)) + START + BEGIN // 24).astype("datetime64[D]")
    year = names.astype("datetime64[Y]").astype(int) + 1970
    yearly = {int(y): float(daily[year == y].sum()) for y in np.unique(year)}
    money = np.cumprod(1 + hourly)  # as if the stake were always 5% of the money there is, looked at every hour
    drop = float((1 - money / np.maximum.accumulate(np.r_[1, money])[1:]).max())
    sharpe = float(daily.mean() / daily.std(ddof=1) * 365**0.5)
    per_day = np.bincount(days, end)
    double = paths(w, trades, 2.0, lift)[:, -1].mean()
    marks = {"t": strength(end, days) > 3, "every year": min(v for y, v in yearly.items() if y <= 2024) > 0, "sharpe": sharpe >= 1, "worst drop": drop <= 0.25, "double costs": double > 0,
             "without the best five days": np.sort(per_day)[:-5].sum() > 0}
    text = (f"{len(trades)} purchases on {len(np.unique(days))} days, {end.mean():+.2%} each after costs and fees (t {strength(end, days):+.1f}), {np.mean(end > 0):.0%} with a profit, worst {end.min():+.0%}, best {end.max():+.0%}\n"
            f"  money {daily.sum():+.0%} in all, Sharpe {sharpe:.2f}, worst drop {drop:.0%}, years " + ", ".join(f"{y} {v:+.0%}" for y, v in yearly.items()) + f"\n  double costs {double:+.2%} each, without the best five days {np.sort(per_day)[:-5].sum() / len(end):+.2%} each")
    return marks, text


def blind(w: World, trades: np.ndarray, luck: np.random.Generator) -> np.ndarray:
    """The same hours, but another coin that can be traded then, chosen by luck."""
    out = trades.copy()
    for n, t in enumerate(trades[:, 1]):
        out[n, 0] = luck.choice(np.flatnonzero(w.can[:, t] & np.isfinite(w.open[:, t + 1])))
    return out


def main(option: str) -> None:
    if option not in ("", "--data", "--check"):
        raise SystemExit(f"unknown option {option}")
    w = load()
    trades = panics(w, first_hour())
    luck = np.random.default_rng(21)
    if option == "--data":  # counts only
        year = (days_of(trades) + START + BEGIN // 24).astype("datetime64[D]").astype("datetime64[Y]").astype(int) + 1970
        for y in np.unique(year):
            of = trades[year == y]
            print(y, "purchases", len(of), "on", len(np.unique(days_of(of))), "days, coins", len(np.unique(of[:, 0])), "| fall, middle", f"{np.median(w.fall[of[:, 0], of[:, 1]]):.0%}", "| most on one day", np.bincount(days_of(of)).max())
        return
    if option == "--check":
        for lift in (0.0, 0.005, 0.01, 0.015, 0.02, 0.03):
            print(f"other coins at the same hours, every purchase made to earn {lift:.1%} more than its costs: passed "
                  f"{np.mean([all(judge(w, blind(w, trades, luck), lift + COST['buy'] + COST['sell'] + 2 * COST['against bitcoin, each way'])[0].values()) for _ in range(60)]):.0%}")
        return
    marks, text = judge(w, trades)
    lucky = np.array([paths(w, blind(w, trades, luck))[:, -1].mean() for _ in range(GUESSERS)])
    mine = paths(w, trades)[:, -1].mean()
    marks["not luck"] = float(np.mean(lucky >= mine)) <= 0.01
    print("STAGE 1:", text, f"\n  other coins at the same hours: middle {np.median(lucky):+.2%} each, best 1% {np.quantile(lucky, 0.99):+.2%}, as good {np.mean(lucky >= mine):.1%}")
    print(" ", "PASS" if all(marks.values()) else "FAIL", {k: bool(v) for k, v in marks.items()})


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "")
