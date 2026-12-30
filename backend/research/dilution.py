"""Betting against coins whose number grows fast, buying those whose number stands still. Plan and marks: docs/findings.md, "Coins that are diluted".

Run from backend: python -m research.dilution --download | --data | --check | (nothing: stage 1)
Number of coins = estimated market value / price, both from Coin Metrics' free community data (CC BY-NC 4.0), saved in data/coin_supply.npz.
"""
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from functools import lru_cache

import httpx
import numpy as np

from research import all_coins, all_futures, young_coins
from research.all_futures import PREFIXES
from research.big_learner import WEEK
from research.both_sides import by_period, worst_drop
from research.toolkit import FIRST, STOP

FILE = all_coins.FILE.with_name("coin_supply.npz")
API = "https://community-api.coinmetrics.io/v4"
MONTHS3, LATE, SMOOTH = 90, 2, 5  # days: growth is measured over 90, known 2 days late, each end is the middle of 5 days
DILUTED, STILL = 0.10, (-0.05, 0.01)  # growth in 90 days. Falls below -5% are moves to a new coin or corrections, not known growth
SIDE, MOST_EACH, LEAST, YOUNG = 0.5, 0.05, 5, 365
MOVED = {"POLUSDT": "2024-12-15"}  # took over all coins of MATIC in September 2024: its growth is unknown until then
COST, GUESSERS = young_coins.COST, 500


def plain(name: str) -> str:
    """1000PEPEUSDT -> pepe"""
    name = name.removesuffix("USDT")
    return next((name[len(p):] for p in sorted(PREFIXES, key=len, reverse=True) if p and name.startswith(p) and len(name) > len(p) + 1), name).lower()


def download() -> None:
    names = np.load(all_futures.FILE)["names"].tolist()
    client = httpx.Client(timeout=60, headers={"User-Agent": "python-research-client/1.0"})

    def ask(url: str, **params) -> dict:
        for wait in (1, 5, 15, 30):
            reply = client.get(url, params=params or None)
            if reply.status_code != 429:
                return reply.raise_for_status().json()
            time.sleep(wait)
        raise SystemExit("asked too often")

    known = {a["asset"] for a in ask(f"{API}/catalog-v2/asset-metrics", metrics="CapMrktEstUSD", page_size=10000)["data"]}
    asked = {n: sorted(a for a in known if a.split("_")[0] == plain(n)) for n in names}  # a short name can belong to several coins: the price decides later
    assets = sorted({a for of in asked.values() for a in of})
    size = np.load(all_futures.FILE)["close"].shape[1]
    row, values = {a: k for k, a in enumerate(assets)}, {m: np.full((len(assets), size), np.nan) for m in ("CapMrktEstUSD", "PriceUSD")}
    for at in range(0, len(assets), 40):
        page = ask(f"{API}/timeseries/asset-metrics", assets=",".join(assets[at : at + 40]), metrics=",".join(values), frequency="1d", page_size=10000, start_time=str(np.datetime64(FIRST, "D")), end_time=str(np.datetime64(STOP - 1, "D")), ignore_unsupported_errors="true")
        while True:
            for r in page["data"]:
                d = int(np.datetime64(r["time"][:10], "D").astype(int)) - FIRST
                if 0 <= d < size:
                    for m in values:
                        values[m][row[r["asset"]], d] = float(r.get(m) or "nan")
            if not page.get("next_page_url"):
                break
            page = ask(page["next_page_url"])
            time.sleep(0.6)
        print(f"{min(at + 40, len(assets))} of {len(assets)}", flush=True)
    np.savez_compressed(FILE, assets=np.array(assets), value=values["CapMrktEstUSD"], price=values["PriceUSD"])


def supply(names: np.ndarray, close: np.ndarray) -> np.ndarray:
    """Number of coins per future and day. A coin belongs to a future only if both prices agree within 5% on nine of ten days."""
    data, out = np.load(FILE), np.full(close.shape, np.nan)
    assets, count = data["assets"].tolist(), np.where((data["value"] > 0) & (data["price"] > 0), data["value"] / np.where(data["price"] > 0, data["price"], np.nan), np.nan)
    for k, n in enumerate(names):
        fits = []
        for i in (i for i, a in enumerate(assets) if a.split("_")[0] == plain(n)):
            ratio = close[k] / data["price"][i]
            ratio = ratio[np.isfinite(ratio)]
            if len(ratio) >= 20:
                unit = min((1, 1e3, 1e4, 1e6), key=lambda u: abs(np.log(np.median(ratio) / u)))
                fits.append((np.mean(np.abs(ratio / unit - 1) < 0.05), len(ratio), i))  # when two agree equally, the longer one
        if fits and max(fits)[0] >= 0.9:
            out[k] = count[max(fits)[2]]
    return out


def growth(count: np.ndarray) -> np.ndarray:
    """How much the number of coins grew in 90 days, as it was known at the close of each day."""
    out, full = np.full(count.shape, np.nan), np.lib.stride_tricks.sliding_window_view(count, SMOOTH, axis=1)
    middle = np.full(count.shape, np.nan)
    middle[:, SMOOTH - 1 :] = np.median(full, axis=2)  # of a day and the 4 days before it
    first = LATE + MONTHS3
    out[:, first:] = middle[:, first - LATE : count.shape[1] - LATE] / middle[:, : count.shape[1] - first] - 1
    return out


@lru_cache(1)
def load() -> dict:
    w, f = young_coins.load(), np.load(all_futures.FILE)
    days = young_coins.period()
    grew = growth(supply(f["names"], f["close"]))
    for name, until in MOVED.items():
        grew[f["names"] == name, : int(np.datetime64(until, "D").astype(int)) - FIRST] = np.nan
    grew = grew[:, days]
    can = w["can"][:, days] & np.isfinite(w["gains"][:, days])
    ever = (can & np.isfinite(grew)).any(1)  # the others can never be chosen
    return {"days": days} | {k: v[ever] for k, v in {"names": w["names"], "grew": grew, "can": can, "age": w["age"][:, days], "change": np.nan_to_num(w["gains"][:, days]), "fees": w["fees"][:, days]}.items()}


def equal(chosen: np.ndarray) -> np.ndarray:
    return chosen * np.minimum(SIDE / np.maximum(chosen.sum(0), 1), MOST_EACH)


def wanted(w: dict, luck: np.ndarray | None = None, oldest: int = 0, same_age: bool = False) -> tuple[np.ndarray, np.ndarray]:
    """What to bet against and what to buy at the close of every day, as shares of the money (coins x days)."""
    can = w["can"] & (w["age"] > oldest)
    against, still = can & (w["grew"] >= DILUTED), can & (w["grew"] >= STILL[0]) & (w["grew"] <= STILL[1])
    if luck is not None:  # equally many on both sides, always preferring the same coins. same_age: also equally many young ones
        known, young, sides = can & (w["grew"] >= STILL[0]), w["age"] <= YOUNG, []
        for group in (known & young, known & ~young) if same_age else (known,):
            place = np.argsort(np.argsort(np.where(group, luck[:, None], 9.0), axis=0, kind="stable"), axis=0)
            n, m = (against & group).sum(0), (still & group).sum(0)
            sides.append((group & (place < n), group & (place >= n) & (place < n + m)))
        against, still = (np.any(side, axis=0) for side in zip(*sides))
    enough = (against.sum(0) >= LEAST) & (still.sum(0) >= LEAST)
    down, up = equal(against & enough), equal(still & enough)
    both = np.minimum(down.sum(0), up.sum(0))  # the same money on both sides
    return down * both / np.maximum(down.sum(0), 1e-9), up * both / np.maximum(up.sum(0), 1e-9)


def trade(w: dict, down: np.ndarray, up: np.ndarray, cost: float = COST, drift: float = 0.0) -> tuple[np.ndarray, np.ndarray]:
    """Money after each week, starting from 1, in 7 parts that trade on different days, and what each coin earned."""
    want = up - down
    change = np.where(down > 0, np.maximum(w["change"] - drift, -1), w["change"])
    earned = want * (change - w["fees"])
    grown = 1 + earned.sum(0)
    had = np.zeros(want.shape)
    had[:, WEEK:] = (want * (1 + change) / grown)[:, :-WEEK]
    factor = (1 - cost * np.abs(want - had).sum(0)) * grown
    factor[-WEEK:] *= 1 - cost * np.abs(want * (1 + change) / grown)[:, -WEEK:].sum(0)
    return np.hstack([np.ones((WEEK, 1)), np.cumprod(factor.reshape(-1, WEEK).T, axis=1)]).mean(0), earned.sum(1) / WEEK


def sharpe(money: np.ndarray) -> float:
    """The 7 parts overlap, so their mean moves too smoothly from week to week. Neighbouring weeks are linked by that, and the link is taken out."""
    change = np.diff(money) / money[:-1]
    link = max(0.0, float(np.corrcoef(change[1:], change[:-1])[0, 1]))
    return float(change.mean() / change.std(ddof=1) * np.sqrt(365 / WEEK / (1 + 2 * link)))


def everything(w: dict, down: np.ndarray, up: np.ndarray, drift: float = 0.0) -> tuple[np.ndarray, dict[str, bool], float, float, np.ndarray]:
    money, per_coin = trade(w, down, up, drift=drift)
    best = np.argsort(per_coin)[-3:]
    keep = ~np.isin(np.arange(len(down)), best)[:, None]
    double, without = trade(w, down, up, 2 * COST, drift)[0][-1] - 1, trade(w, down * keep, up * keep, drift=drift)[0][-1] - 1
    return money, young_coins.judge(money, w["days"], double, without) | {"sharpe": sharpe(money) >= 1}, double, without, best


def main(option: str) -> None:
    if option not in ("", "--data", "--check"):
        raise SystemExit(f"unknown option {option}")
    w = load()
    luck = lambda kind, n: np.random.default_rng([kind, n]).random(len(w["names"]))
    if option == "--data":  # counts only
        down, up = wanted(w)
        year = (w["days"] + FIRST).astype("datetime64[D]").astype("datetime64[Y]").astype(int) + 1970
        for y in np.unique(year):
            d = year == y
            print(y, "can be traded a day", int(np.median(w["can"][:, d].sum(0))), "| growth known", int(np.median((w["can"] & np.isfinite(w["grew"]))[:, d].sum(0))), "| bet against", np.quantile((down > 0)[:, d].sum(0), [0, 0.5, 1]).astype(int),
                  "| bought", np.quantile((up > 0)[:, d].sum(0), [0, 0.5, 1]).astype(int), "| days without a trade", int((down.sum(0) == 0)[d].sum()), "| money on each side", down.sum(0)[d].mean().round(2),
                  "| younger than a year: against", f"{np.mean(w['age'][:, d][down[:, d] > 0] <= 365):.0%}", "bought", f"{np.mean(w['age'][:, d][up[:, d] > 0] <= 365):.0%}")
        return
    if option == "--check":
        drifts = (0.0, 0.005, 0.01, 0.015, 0.02)

        def passes(n: int) -> list[bool]:
            sides = wanted(w, luck(11, n))
            return [all(everything(w, *sides, drift)[1].values()) for drift in drifts]

        with ThreadPoolExecutor(4) as pool:
            for drift, share in zip(drifts, np.mean(list(pool.map(passes, range(100))), axis=0)):
                print(f"coins chosen by luck, those bet against are made to fall {drift:.1%} more a week: passed {share:.0%}")
        return
    with ThreadPoolExecutor(4) as pool:
        blind, alike = (np.array(list(pool.map(lambda n: trade(w, *wanted(w, luck(kind, n), same_age=same))[0][-1], range(GUESSERS)))) for kind, same in ((10, False), (14, True)))
    down, up = wanted(w)
    money, marks, double, without, best = everything(w, down, up)
    marks["not luck"] = max(float(np.mean(b >= money[-1])) for b in (blind, alike)) <= 0.01
    print(f"STAGE 1: {money[-1] - 1:+.0%} after costs and fees, Sharpe {sharpe(money):.2f}, worst drop {worst_drop(money):.0%}, years " + ", ".join(f"{y} {v:+.0%}" for y, v in by_period(money, w["days"], 4).items()))
    print(f"  double costs {double:+.0%}, without {', '.join(w['names'][best])} {without:+.0%}; blind: middle {np.median(blind) - 1:+.0%}, best 1% {np.quantile(blind, 0.99) - 1:+.0%}, as good {np.mean(blind >= money[-1]):.1%}; blind with equally many young coins: middle {np.median(alike) - 1:+.0%}, as good {np.mean(alike >= money[-1]):.1%}")
    for name, sides in (("only coins older than a year", wanted(w, oldest=365)), ("only the bets against", (down, 0 * up)), ("only the purchases", (0 * down, up))):
        m = trade(w, *sides)[0]
        print(f"  {name}: {m[-1] - 1:+.0%}, Sharpe {sharpe(m):.2f}, worst drop {worst_drop(m):.0%}")
    print(" ", "PASS" if all(marks.values()) else "FAIL", {k: bool(v) for k, v in marks.items()})


if __name__ == "__main__":
    chosen = sys.argv[1] if len(sys.argv) > 1 else ""
    download() if chosen == "--download" else main(chosen)
