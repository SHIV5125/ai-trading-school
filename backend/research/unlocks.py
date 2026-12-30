"""Betting against a coin in the 30 days before many of its locked coins become free. Plan and marks: docs/findings.md, "Before locked coins become free".

Run from backend: python -m research.unlocks events | strength | run
Needs data/unlocks/emissionsIndex.json (https://defillama-datasets.llama.fi/emissionsIndex), data/daily_all.npz and data/daily_futures.npz.
"""
import json
import sys
from collections import defaultdict
from dataclasses import dataclass

import numpy as np

from research import all_coins, all_futures
from research.all_fees import before
from research.toolkit import DAYS, FIRST

LIST = all_coins.FILE.parent / "unlocks" / "emissionsIndex.json"
WAIT, LEAST, COST, TRADING, FORCED, SPIKE, BLIND = 30, 0.01, 0.0015, 5e6, 0.90, 0.02, 500
BASKET = 20  # the most traded coins at the start, bought together against every bet. Ethereum alone left too much noise: 5% per bet was found in 12% of the cases
LEFT_OUT = {"FLOW", "LINK", "COMP", "YFI", "FXS", "CVX", "HBAR", "IOTA", "NEAR", "GRT"}  # reasons in the plan


@dataclass
class Prices:
    names: np.ndarray
    open: np.ndarray  # futures, coins x days
    high: np.ndarray  # highest price of the day as a multiple of its first one, from the coin itself
    fees: np.ndarray
    may: np.ndarray  # enough trading in the 30 days before
    trading: np.ndarray  # dollars a day in the 30 days before


def load() -> Prices:
    s, f = dict(np.load(all_coins.FILE)), dict(np.load(all_futures.FILE))
    assert (s["names"] == f["names"]).all()
    trading = np.nan_to_num(before(s["dollars"], WAIT))
    may = (trading >= TRADING) & np.isfinite(f["open"])
    return Prices(f["names"], f["open"], np.nan_to_num(s["high"] / s["open"], nan=1.0), np.nan_to_num(f["fees"]), may, trading)


def can(p: Prices) -> np.ndarray:
    """Coins x unlock days: could a bet start 30 days before and end on this day?"""
    out = np.zeros(p.open.shape, bool)
    out[:, WAIT:] = p.may[:, :-WAIT] & np.isfinite(p.open[:, WAIT:])
    return out


def events(p: Prices, projects: list[dict]) -> np.ndarray:
    """(coin, unlock day). Uses dates and amounts only."""
    names, possible, found = {n: k for k, n in enumerate(p.names.tolist())}, can(p), []
    for project in projects:
        symbol = ((project.get("tokenPrice") or [{}])[0].get("symbol") or "").upper()
        k, everything = names.get(symbol + "USDT"), float(project.get("maxSupply") or 0)
        if k is None or symbol in LEFT_OUT or not everything:
            continue
        free = defaultdict(float)
        for event in project.get("unlockEvents") or []:
            for part in event.get("cliffAllocations") or []:
                if not (symbol == "ARB" and "treasury" in part["recipient"].lower()):
                    free[int(event["timestamp"]) // 86_400 - FIRST] += part.get("amount") or 0
        last = -WAIT
        for day in sorted(d for d, amount in free.items() if amount / everything >= LEAST):
            if 0 <= day < DAYS and possible[k, day] and day - last >= WAIT:
                found.append((k, day))
                last = day
    return np.array(found)


def basket(p: Prices, k: int, days: np.ndarray, stop: int) -> float:
    """Profit of the 20 most traded coins, the same money in each, without coin k, after their fees. One that vanishes stays at its last price."""
    begin = days[0]
    wish = np.where(p.may[:, begin], p.trading[:, begin], -1.0)
    wish[k] = -1.0
    chosen = [c for c in np.argsort(-wish, kind="stable")[:BASKET] if wish[c] > 0]
    level = p.open[chosen][:, begin : stop + 1] / p.open[chosen][:, [begin]]
    for t in range(1, level.shape[1]):
        level[:, t] = np.where(np.isfinite(level[:, t]), level[:, t], level[:, t - 1])
    return float((level[:, -1] - 1 - (p.fees[chosen][:, begin:stop] * level[:, :-1]).sum(1)).mean())


def earned(p: Prices, bets: np.ndarray) -> np.ndarray:
    """Profit of every bet as a part of its size, after costs and fees."""
    out = np.empty(len(bets))
    for n, (k, end) in enumerate(bets):
        days = np.arange(end - WAIT, end)
        level = p.open[k, days] / p.open[k, days[0]]
        gone = np.flatnonzero(np.nan_to_num(level * p.high[k, days]) * (1 + SPIKE) >= 1 + FORCED)
        stop = days[gone[0]] if len(gone) else end  # closed by force during this day; the basket is then sold at the next first price
        fees = (p.fees[k, days] * np.nan_to_num(level, nan=1.0))[days < stop].sum()
        out[n] = (-FORCED if len(gone) else 1 - p.open[k, end] / p.open[k, days[0]]) + basket(p, k, days, min(stop + 1, end)) + fees - 4 * COST
    return out


def months_of(bets: np.ndarray) -> np.ndarray:
    return (np.datetime64(FIRST, "D") + bets[:, 1]).astype("datetime64[M]").astype(int)


def t_by_month(values: np.ndarray, months: np.ndarray) -> float:
    """Bets of one month are not independent, so a month counts once, with its sum around the average (clustered)."""
    rest = values - values.mean()
    sums = np.array([rest[months == m].sum() for m in np.unique(months)])
    count = len(sums)
    return float(values.mean() * len(values) / np.sqrt((sums**2).sum() * count / (count - 1)))


def blind(p: Prices, bets: np.ndarray, luck: np.random.Generator, possible: np.ndarray) -> np.ndarray:
    """The same days, but other coins that could be traded then."""
    out = bets.copy()
    for n, (k, day) in enumerate(bets):
        choice = np.flatnonzero(possible[:, day])
        out[n, 0] = luck.choice(choice[choice != k])
    return out


def judge(p: Prices, bets: np.ndarray, needed: float = 3.0) -> tuple[dict[str, bool], str]:
    values, months, luck, possible = earned(p, bets), months_of(bets), np.random.default_rng(11), can(p)
    others = np.array([earned(p, blind(p, bets, luck, possible)).mean() for _ in range(BLIND)])
    coins = np.unique(bets[:, 0])
    total, own = (np.array([f(values[bets[:, 0] == k]) for k in coins]) for f in (np.sum, np.mean))
    fewer, late = ~np.isin(bets[:, 0], coins[np.argsort(total)[-3:]]), months >= np.datetime64("2024-01", "M").astype(int)
    t, years = t_by_month(values, months), 1970 + months // 12
    marks = {"t": values.mean() > 0 and t > needed, "both parts": values[~late].mean() > 0 and values[late].mean() > 0, "not luck": np.mean(others >= values.mean()) <= 0.01,
             "without 3 best coins": values[fewer].mean() > 0, "average coin": own.mean() > 0}
    text = (f"{len(values)} bets on {len(coins)} coins: {values.mean():+.1%} each (t {t:+.1f}), middle {np.median(values):+.1%}, won {np.mean(values > 0):.0%}, worst {values.min():+.0%}, best {values.max():+.0%}\n"
            f"  until 2023 {values[~late].mean():+.1%}, from 2024 {values[late].mean():+.1%} | " + ", ".join(f"{y} {values[years == y].mean():+.1%} ({np.sum(years == y)})" for y in np.unique(years))
            + f"\n  without {', '.join(p.names[coins[np.argsort(total)[-3:]]])} {values[fewer].mean():+.1%}, average of the coins' averages {own.mean():+.1%}"
            f"\n  blind sellers: middle {np.median(others):+.1%}, best 1% {np.quantile(others, 0.99):+.1%}, as good {np.mean(others >= values.mean()):.1%}")
    return {k: bool(v) for k, v in marks.items()}, text


def main(what: str) -> None:
    p = load()
    bets = events(p, json.loads(LIST.read_text(encoding="utf-8"))["data"])
    months = months_of(bets)
    if what == "events":
        coins, count = np.unique(bets[:, 0], return_counts=True)
        print(len(bets), "bets on", len(coins), "coins in", len(np.unique(months)), "months:", {int(y): int(n) for y, n in zip(*np.unique(1970 + months // 12, return_counts=True))})
        print(", ".join(f"{p.names[k]} {n}" for n, k in sorted(zip(count.tolist(), coins.tolist()), reverse=True)))
    elif what == "strength":
        luck, possible = np.random.default_rng(5), can(p)
        runs = [earned(p, blind(p, bets, luck, possible)) for _ in range(200)]
        usual = np.mean([r.mean() for r in runs])
        for lift in (0.0, 0.05, 0.10):
            print(f"advantage {lift:.0%} per bet: found (t above 3) in {np.mean([t_by_month(r - usual + lift, months) > 3 for r in runs]):.0%} of 200 cases")
    elif what == "run":
        marks, text = judge(p, bets)
        print(f"{text}\n  {'PASS' if all(marks.values()) else 'FAIL'} {marks}")
    else:
        raise SystemExit(__doc__)


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "")
