"""Buying coins that are cheap against what their project earns, betting against dear ones. Plan and marks: docs/findings.md, "Coins against their income".

Run from backend: python -m research.coin_income --data | --check | (nothing: stage 1)
Income: DefiLlama (data/coin_income.npz). Number of coins: Coin Metrics (research/dilution.py). Prices: Binance futures.
"""
import sys
from concurrent.futures import ThreadPoolExecutor
from functools import lru_cache

import numpy as np

from research import all_coins, all_futures, dilution, young_coins
from research.both_sides import by_period, worst_drop
from research.dilution import sharpe
from research.toolkit import FIRST

FILE = all_coins.FILE.with_name("coin_income.npz")
KIND = "fees"  # what users pay; the project's own part is known for fewer coins
MONTHS3, LATE, LEAST_INCOME, PART = 90, 2, 1e6, 1 / 3  # income of 90 days, known 2 days late, at least a million dollars a year


def income(names: np.ndarray, size: int) -> np.ndarray:
    """Dollars a year, from the last 90 days, only where the numbers were already public on that day."""
    data, out = np.load(FILE), np.full((len(names), size), np.nan)
    row, at = {n: k for k, n in enumerate(names.tolist())}, data["day"].astype("datetime64[D]").astype(int) - FIRST
    inside = (at >= 0) & (at < size)
    daily = np.full(out.shape, np.nan)
    for n, values, since in zip(data["names"].tolist(), data[KIND], data["public_from"].astype("datetime64[D]")):
        if n in row and not np.isnat(since):
            daily[row[n], at[inside]] = values[inside]
            out[row[n], max(0, int(since.astype(int)) - FIRST) + LATE :] = 0
    full = np.lib.stride_tricks.sliding_window_view(daily, MONTHS3, axis=1).sum(2) * 365 / MONTHS3  # NaN when a day is missing
    year = np.full(out.shape, np.nan)
    year[:, MONTHS3 - 1 + LATE :] = full[:, : size - MONTHS3 + 1 - LATE]
    return out + year


@lru_cache(1)
def load() -> dict:
    w, f, days = young_coins.load(), np.load(all_futures.FILE), young_coins.period()
    count = np.full(f["close"].shape, np.nan)
    count[:, LATE:] = dilution.supply(f["names"], f["close"])[:, :-LATE]
    spot = np.load(all_coins.FILE)["close"]  # dollars for one coin; a future can be a contract on 1000
    earns = income(f["names"], count.shape[1])
    price = (count * spot / np.where(earns >= LEAST_INCOME, earns, np.nan))[:, days]
    can = w["can"][:, days] & np.isfinite(w["gains"][:, days]) & np.isfinite(price)
    ever = can.any(1)
    return {"days": days} | {k: v[ever] for k, v in {"names": w["names"], "price": price, "can": can, "change": np.nan_to_num(w["gains"][:, days]), "fees": w["fees"][:, days]}.items()}


def wanted(w: dict, luck: np.ndarray | None = None) -> tuple[np.ndarray, np.ndarray]:
    """Bets against the dearest third and purchases of the cheapest third at the close of every day, as shares of the money."""
    order = np.where(w["can"], w["price"] if luck is None else luck[:, None], np.inf)
    place, many = np.argsort(np.argsort(order, axis=0, kind="stable"), axis=0), w["can"].sum(0)
    side = np.floor(many * PART).astype(int) * (np.floor(many * PART) >= dilution.LEAST)
    return dilution.equal(w["can"] & (place >= many - side)), dilution.equal(place < side)


def main(option: str) -> None:
    if option not in ("", "--data", "--check"):
        raise SystemExit(f"unknown option {option}")
    w = load()
    luck = lambda kind, n: np.random.default_rng([kind, n]).random(len(w["names"]))
    if option == "--data":  # counts only
        year = (w["days"] + FIRST).astype("datetime64[D]").astype("datetime64[Y]").astype(int) + 1970
        down, up = wanted(w)
        for y in np.unique(year):
            d = year == y
            print(y, "coins with a price against income", np.quantile(w["can"][:, d].sum(0), [0, 0.5, 1]).astype(int), "| on each side", np.quantile((up > 0)[:, d].sum(0), [0, 0.5, 1]).astype(int), "| days without a trade", int((up.sum(0) == 0)[d].sum()),
                  "| money on each side", up.sum(0)[d].mean().round(2), "| price against income, quarters", np.nanquantile(np.where(w["can"], w["price"], np.nan)[:, d], [0.25, 0.5, 0.75]).round(1))
        return
    with ThreadPoolExecutor(4) as pool:
        if option == "--check":
            drifts = (0.0, 0.005, 0.01, 0.015, 0.02)

            def passes(n: int) -> list[bool]:
                sides = wanted(w, luck(13, n))
                return [all(dilution.everything(w, *sides, drift)[1].values()) for drift in drifts]

            for drift, share in zip(drifts, np.mean(list(pool.map(passes, range(100))), axis=0)):
                print(f"coins chosen by luck, those bet against are made to fall {drift:.1%} more a week: passed {share:.0%}")
            return
        blind = np.array(list(pool.map(lambda n: dilution.trade(w, *wanted(w, luck(12, n)))[0][-1], range(dilution.GUESSERS))))
    down, up = wanted(w)
    money, marks, double, without, best = dilution.everything(w, down, up)
    marks["not luck"] = float(np.mean(blind >= money[-1])) <= 0.01
    print(f"STAGE 1: {money[-1] - 1:+.0%} after costs and fees, Sharpe {sharpe(money):.2f}, worst drop {worst_drop(money):.0%}, years " + ", ".join(f"{y} {v:+.0%}" for y, v in by_period(money, w["days"], 4).items()))
    print(f"  double costs {double:+.0%}, without {', '.join(w['names'][best])} {without:+.0%}; blind: middle {np.median(blind) - 1:+.0%}, best 1% {np.quantile(blind, 0.99) - 1:+.0%}, as good {np.mean(blind >= money[-1]):.1%}")
    for name, sides in (("only the bets against", (down, 0 * up)), ("only the purchases", (0 * down, up))):
        m = dilution.trade(w, *sides)[0]
        print(f"  {name}: {m[-1] - 1:+.0%}, Sharpe {sharpe(m):.2f}, worst drop {worst_drop(m):.0%}")
    print(" ", "PASS" if all(marks.values()) else "FAIL", {k: bool(v) for k, v in marks.items()})


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "")
