"""Betting against young coins and buying old ones for the same money. Plan and marks: docs/findings.md, "Betting against young coins".

Run from backend: python -m research.young_coins --data | --check | (nothing: stage 1)
Needs data/daily_all.npz and data/daily_futures.npz. --data also asks Binance for the true first day of every coin (data/first_days.json).
"""
import json
import sys
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor
from functools import lru_cache

import httpx
import numpy as np

from research import all_coins, all_futures
from research.big_learner import WEEK, earned, window
from research.both_sides import by_period, fees_paid, sharpe, worst_drop
from research.toolkit import FIRST

FIRST_DAYS = all_coins.FILE.with_name("first_days.json")
START, COST, GUESSERS = "2021-01-01", 0.0015, 500
YOUNG, FUTURES_FOR, LEAST_TRADING, LEAST, MOST_EACH, SIDE, OLD = (14, 365), 7, 5e6, 5, 0.05, 0.5, 20
PAIRS = ("USDT", "BTC", "ETH", "BNB", "BUSD")
# New name <- old name of the same project, exchanged one for one or by a fixed number.
RENAMED = dict(XNO="NANO", LUNC="LUNA", STRAX="STRAT", FIRO="XZC", KAIA="KLAY", POL="MATIC", RENDER="RNDR", S="FTM", COMBO="COCOS", BEAMX="MC", VANRY="TVK", EPX="EPS", POLYX="POLY", HIFI="MFT", LEVER="RAMP",
               PUNDIX="NPXS", G="GAL", AGIX="AGI", GLM="GNT", XEC="BCHA", BTTC="BTT", LUMIA="ORN", T="KEEP", GFT="GTO", OOKI="BZRX", MULTI="ANY", D="DAR", AAVE="LEND", BETH="ETH")


def first_days() -> None:
    """The first day a coin traded against anything at Binance. Nothing about its price is kept."""
    names = [n.removesuffix("USDT") for n in np.load(all_coins.FILE)["names"].tolist()]
    client = httpx.Client(timeout=30, limits=httpx.Limits(max_connections=8))

    def ask(pair: str) -> int | None:
        reply = client.get("https://data-api.binance.vision/api/v3/klines", params={"symbol": pair, "interval": "1d", "startTime": 0, "limit": 1})
        if reply.status_code == 400:  # no such pair
            return None
        reply.raise_for_status()
        return reply.json()[0][0] // 86_400_000 if reply.json() else None

    with ThreadPoolExecutor(8) as pool:
        wanted = [(n, old + quote) for n in names for old in {n, RENAMED.get(n, n)} for quote in PAIRS]
        found = {}
        for (n, _), day in zip(wanted, pool.map(lambda w: ask(w[1]), wanted)):
            if day:
                found[n] = min(day, found.get(n, day))
    FIRST_DAYS.write_text(json.dumps(found))


@lru_cache(1)
def load() -> dict:
    s, f = np.load(all_coins.FILE), np.load(all_futures.FILE)
    names, birth = s["names"], json.loads(FIRST_DAYS.read_text())
    spot, future = s["close"], {k: f[k] for k in ("open", "close", "fees")}
    days = np.arange(spot.shape[1])
    seen = np.array([np.flatnonzero(np.isfinite(r))[0] if np.isfinite(r).any() else 99_999 for r in spot])
    born = np.minimum(seen, [birth.get(n.removesuffix("USDT"), 10**6) - FIRST for n in names])
    listed = np.array([np.flatnonzero(np.isfinite(r))[0] if np.isfinite(r).any() else 99_999 for r in future["close"]])
    age = days[None] - born[:, None]
    two_weeks, month = (np.nan_to_num(window(s["dollars"], n, np.mean)) for n in (14, 30))
    can = np.isfinite(future["close"]) & (days[None] - listed[:, None] >= FUTURES_FOR) & np.isfinite(spot)
    return {"names": names, "age": age, "can": can & (two_weeks > LEAST_TRADING), "old": can & (age > YOUNG[1]) & (month > LEAST_TRADING), "month": month, "gains": earned(future), "fees": fees_paid(future["fees"])}


def wanted(w: dict, d: int, ages: tuple[int, int], luck: np.ndarray | None = None) -> tuple[np.ndarray, np.ndarray]:
    """What to bet against and what to buy at the close of day d, as shares of the money."""
    known = np.isfinite(w["gains"][:, d])
    against = np.flatnonzero(w["can"][:, d] & known & (w["age"][:, d] >= ages[0]) & (w["age"][:, d] <= ages[1]))
    old = np.flatnonzero(w["old"][:, d] & known)
    if luck is not None:  # equally many old coins, always preferring the same ones
        against = old[np.argsort(luck[old])[: len(against)]]
    down, up = np.zeros(len(known)), np.zeros(len(known))
    if len(against) >= LEAST and len(old) >= OLD:
        down[against] = min(SIDE / len(against), MOST_EACH)
        buy = old[np.argsort(-w["month"][old, d], kind="stable")[:OLD]]
        up[buy] = down.sum() / OLD
    return down, up


def trade(w: dict, days: np.ndarray, ages: tuple[int, int] = YOUNG, cost: float = COST, luck: np.ndarray | None = None, buy: bool = True, without: tuple = (), drift: float = 0.0) -> tuple[np.ndarray, np.ndarray]:
    """Money after each week, starting from 1, in 7 parts that trade on different days, and what each coin earned as a bet against it."""
    rounds = len(days) // WEEK
    money, per_coin = np.ones((WEEK, rounds + 1)), np.zeros(len(w["names"]))
    for part in range(WEEK):
        had = np.zeros(len(per_coin))
        for r in range(rounds):
            d = days[r * WEEK + part]
            down, up = wanted(w, d, ages, luck)
            down[list(without)] = 0
            want = up * buy - down
            change = np.nan_to_num(w["gains"][:, d])
            change = np.where(down > 0, np.maximum(change - drift, -1), change)
            per_coin -= down * (change - w["fees"][:, d]) / WEEK
            grown = 1 + (want * (change - w["fees"][:, d])).sum()
            money[part, r + 1] = money[part, r] * (1 - cost * np.abs(want - had).sum()) * grown
            had = want * (1 + change) / grown
        money[part, -1] *= 1 - cost * np.abs(had).sum()
    return money.mean(0), per_coin


def period() -> np.ndarray:
    last = load()["gains"].shape[1] - WEEK - 1
    days = np.arange(int(np.datetime64(START, "D").astype(int)) - FIRST - 1, last)
    return days[: len(days) // WEEK * WEEK]


def judge(money: np.ndarray, days: np.ndarray, double: float, without: float) -> dict[str, bool]:
    years, months = by_period(money, days, 4), by_period(money, days, 7)
    return {"every year": min(v for y, v in years.items() if "2021" <= y <= "2024") > 0, "sharpe": sharpe(money) >= 1, "worst drop": worst_drop(money) <= 0.25, "double costs": double > 0,
            "without best month": money[-1] / (1 + max(months.values())) > 1, "without best 3 coins": without > 0}


def everything(luck: np.ndarray | None = None, drift: float = 0.0) -> tuple[np.ndarray, dict[str, bool], float, float, np.ndarray]:
    w, days = load(), period()
    money, per_coin = trade(w, days, luck=luck, drift=drift)
    best = np.argsort(per_coin)[-3:]
    double, without = trade(w, days, cost=2 * COST, luck=luck, drift=drift)[0][-1] - 1, trade(w, days, luck=luck, without=tuple(best), drift=drift)[0][-1] - 1
    return money, judge(money, days, double, without), double, without, best


def one_blind(number: int) -> float:
    return trade(load(), period(), luck=np.random.default_rng([10, number]).random(len(load()["names"])))[0][-1]


def planted(job: tuple[int, float]) -> bool:
    return all(everything(np.random.default_rng([11, job[0]]).random(len(load()["names"])), job[1])[1].values())


def main(option: str) -> None:
    if option not in ("", "--data", "--check"):
        raise SystemExit(f"unknown option {option}")
    if option == "--data":
        first_days()
        w, days = load(), period()
        young = w["can"] & (w["age"] >= YOUNG[0]) & (w["age"] <= YOUNG[1])
        for y in range(2021, 2025):
            inside = [d for d in days if str(np.datetime64(FIRST + int(d), "D")).startswith(str(y))]
            print(y, "young coins a day: middle", int(np.median(young[:, inside].sum(0))), "least", young[:, inside].sum(0).min(), "| old:", int(np.median(w["old"][:, inside].sum(0))),
                  "| days without a trade", sum(not wanted(w, d, YOUNG)[0].any() for d in inside), "| young ones:", " ".join(n.removesuffix("USDT") for n in w["names"][young[:, inside].any(1)]))
        return
    with ProcessPoolExecutor(4) as pool:
        if option == "--check":
            for drift in (0.0, 0.01, 0.02, 0.03):
                print(f"bets against old coins chosen by luck that are made to fall {drift:.0%} more a week: passed {np.mean(list(pool.map(planted, [(n, drift) for n in range(60)]))):.0%}")
            return
        luck = np.array(list(pool.map(one_blind, range(GUESSERS), chunksize=25)))
    w, days = load(), period()
    money, marks, double, without, best = everything()
    marks["not luck"] = float(np.mean(luck >= money[-1])) <= 0.01
    print(f"STAGE 1: {money[-1] - 1:+.0%} after costs and fees, Sharpe {sharpe(money):.2f}, worst drop {worst_drop(money):.0%}, years " + ", ".join(f"{y} {v:+.0%}" for y, v in by_period(money, days, 4).items()))
    print(f"  double costs {double:+.0%}, without {', '.join(w['names'][best])} {without:+.0%}; blind: middle {np.median(luck) - 1:+.0%}, best 1% {np.quantile(luck, 0.99) - 1:+.0%}, as good {np.mean(luck >= money[-1]):.1%}")
    for name, more in (("days 14 to 90", {"ages": (14, 90)}), ("days 91 to 365", {"ages": (91, 365)}), ("without buying old coins", {"buy": False})):
        m = trade(w, days, **more)[0]
        print(f"  {name}: {m[-1] - 1:+.0%}, Sharpe {sharpe(m):.2f}, worst drop {worst_drop(m):.0%}")
    print(" ", "PASS" if all(marks.values()) else "FAIL", {k: bool(v) for k, v in marks.items()})


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "")
