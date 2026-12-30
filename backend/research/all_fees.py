"""Collecting the futures fee on every coin. Plan and marks: docs/findings.md, "Collecting the futures fee on every coin".

Run from backend: python -m research.all_fees --data | --check | (nothing: stage 1)
Needs data/daily_all.npz, data/daily_futures.npz and the French factor file in data/french (for the interest of short US government bonds).
"""
import io
import re
import sys
import zipfile
from dataclasses import dataclass

import numpy as np

from research import all_coins, all_futures
from research.toolkit import FIRST

BILLS = all_coins.FILE.parent / "french" / "F-F_Research_Data_Factors_CSV.zip"
START, END = "2021-01-01", "2025-02-10"  # the last day only closes what is open
IN, OUT, DAYS, COST, MONEY, ADJUST, FORCED, SPIKE = 0.10, 0.03, 30, 0.0015, 2.0, 0.25, 0.90, 0.02
MOST, LEAST_TRADING, GUESSERS = 20, 5e6, 500


@dataclass
class Prices:
    names: np.ndarray
    spot: np.ndarray  # first price of the day, coins x days
    high: np.ndarray
    last: np.ndarray
    future: np.ndarray
    future_last: np.ndarray
    fee: np.ndarray  # paid to those who bet against the coin, whole day
    dollars: np.ndarray


def number_of(day: str) -> int:
    return int(np.datetime64(day, "D").astype(int)) - FIRST


def load() -> Prices:
    s, f = np.load(all_coins.FILE), np.load(all_futures.FILE)
    assert (s["names"] == f["names"]).all()
    return Prices(s["names"], s["open"], s["high"], s["close"], f["open"], f["close"], f["fees"], s["dollars"])


def before(values: np.ndarray, days: int) -> np.ndarray:
    """Average of the `days` days before each day. Unknown when one of them is."""
    out = np.full(values.shape, np.nan)
    filled = np.cumsum(np.nan_to_num(values), 1)
    known = np.cumsum(np.isfinite(values), 1)
    total, count = (np.concatenate([c[:, days - 1 : days], c[:, days:] - c[:, :-days]], 1) for c in (filled, known))
    out[:, days:] = np.where(count == days, total / days, np.nan)[:, :-1]
    return out


def signal(p: Prices, late: int = 0) -> tuple[np.ndarray, np.ndarray]:
    """Fee a year as it looked over the last 30 days, and which coins may be started."""
    usual, trading = before(p.fee, DAYS) * 365, before(p.dollars, DAYS)
    may = (trading >= LEAST_TRADING) & np.isfinite(p.spot) & np.isfinite(p.future) & np.isfinite(usual)
    if late:
        usual = np.concatenate([np.full((len(usual), late), np.nan), usual[:, :-late]], 1)
        may[:, late:] &= may[:, :-late].copy()
    return usual, may


def trade(p: Prices, usual: np.ndarray, may: np.ndarray, a: int, b: int, cost: float = COST) -> dict:
    """The account every day from the first price of day a to that of day b. Starts with 1."""
    money, path, forced, starts = 1.0, [1.0], 0, 0
    earned, held = np.zeros(len(p.names)), {}  # coin -> [size, spot then, future then, profit of the futures since then]
    days_held = 0
    for t in range(a, b):
        def book(coin, profit):
            nonlocal money
            money += profit
            earned[coin] += profit

        for k in list(held):
            size, spot, future, _ = held[k]
            here = np.isfinite(p.spot[k, t]) and np.isfinite(p.future[k, t])
            if not here or (np.isfinite(usual[k, t]) and usual[k, t] < OUT):
                book(k, -2 * cost * size * (p.spot[k, t] / spot if here else 1))
                del held[k]
            elif abs(p.future[k, t] / future - 1) >= ADJUST:
                new = money / MOST / MONEY
                book(k, -2 * cost * abs(new - size * p.spot[k, t] / spot))
                held[k] = [new, p.spot[k, t], p.future[k, t], 0.0]
        free = MOST - len(held)
        if free > 0:
            wish = np.where(may[:, t] & np.isfinite(usual[:, t]) & (usual[:, t] > IN), usual[:, t], -np.inf)
            wish[list(held)] = -np.inf
            for k in np.argsort(-wish, kind="stable")[:free]:
                if wish[k] == -np.inf:
                    break
                size = money / MOST / MONEY
                book(k, -2 * cost * size)
                held[k] = [size, p.spot[k, t], p.future[k, t], 0.0]
                starts += 1
        days_held += len(held)
        for k in list(held):
            size, spot, future, since = held[k]
            tomorrow = [p.spot[k, t + 1], p.future[k, t + 1]]
            ends = not np.isfinite(tomorrow).all()  # a contract or coin that ends is closed at its last price
            s, f = (p.last[k, t], p.future_last[k, t]) if ends else tomorrow
            top = p.future[k, t] / future * p.high[k, t] / p.spot[k, t] * (1 + SPIKE)
            gone = top >= 1 + FORCED
            change = size * (p.future[k, t] - f) / future
            if gone:  # all the security is lost, whatever the price did later that day
                change = -(MONEY - 1) * size - since
            fee = 0.0 if gone else np.nan_to_num(p.fee[k, t]) * size * p.future[k, t] / future
            book(k, size * (s - p.spot[k, t]) / spot + change + fee)
            held[k][3] = since + change
            if gone or ends:
                book(k, -2 * cost * size * s / spot)
                forced += gone
                del held[k]
        path.append(money)
    for k, (size, spot, *_) in held.items():
        money -= 2 * cost * size * p.spot[k, b] / spot
        earned[k] -= 2 * cost * size * p.spot[k, b] / spot
    path[-1] = money
    return {"path": np.array(path), "earned": earned, "forced": forced, "starts": starts, "held": days_held / (b - a)}


def bills() -> dict[str, float]:
    """Interest of short US government bonds, by month."""
    with zipfile.ZipFile(BILLS) as z:
        text = z.read(z.namelist()[0]).decode("latin-1")
    return {f"{r[0]}-{r[1]}": float(r[2]) / 100 for r in re.findall(r"^\s*(\d{4})(\d\d),(?:[^,\n]*,){3}\s*([-\d.]+)", text, re.M)}


def by(path: np.ndarray, a: int, letters: int) -> tuple[np.ndarray, np.ndarray]:
    """Growth in each month (7 letters of the date) or year (4)."""
    names = np.array([str(np.datetime64(FIRST + a + i, "D"))[:letters] for i in range(len(path) - 1)])
    change, periods = np.diff(np.log(path)), np.unique(names)
    return periods, np.array([np.expm1(change[names == n].sum()) for n in periods])


def above_bills(path: np.ndarray, a: int) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    interest, (names, grown) = bills(), by(path, a, 7)
    part = np.ones(len(names))
    part[-1] = min(1.0, ((len(path) - 1 + a + FIRST) - int(np.datetime64(names[-1], "D").astype(int))) / 30)  # the last month is not whole
    return names, grown, grown - np.array([interest[n] for n in names]) * part


def blind(p: Prices, usual: np.ndarray, may: np.ndarray, a: int, b: int, number: int) -> float:
    """Every coin is judged by the fees of another coin that can be traded on that day at the start of the test or later."""
    luck = np.random.default_rng([9, number])
    alive = np.flatnonzero(np.isfinite(usual[:, a:b]).any(1))
    other = usual.copy()
    other[alive] = usual[luck.permutation(alive)]
    return trade(p, np.where(np.isfinite(p.future), other, np.nan), may, a, b)["path"][-1]


def strength(over: np.ndarray, months: int = 6) -> float:
    """t of the average. Fees come in waves, so good months follow good months and count for less (Newey and West)."""
    z, n = over - over.mean(), len(over)
    spread = z @ z + 2 * sum((1 - h / (months + 1)) * (z[h:] @ z[:-h]) for h in range(1, months + 1))
    return float(over.mean() / (spread / n / n) ** 0.5)


def judge(p: Prices, a: int, b: int) -> tuple[dict, str]:
    usual, may = signal(p)
    r = trade(p, usual, may, a, b)
    path, years = r["path"], (b - a) / 365.25
    names, _, over = above_bills(path, a)
    total = lambda x: float(np.log1p(x).sum())
    excess = lambda q: total(above_bills(q, a)[2])
    best3 = np.argsort(r["earned"])[-3:]
    fewer = may.copy()
    fewer[best3] = False
    year, grown = by(path, a, 4)
    interest = bills()
    whole = [i for i, y in enumerate(year) if f"{y}-12" in names and f"{y}-01" in names]
    beat = [grown[i] > np.prod([1 + interest[f"{year[i]}-{m:02}"] for m in range(1, 13)]) - 1 for i in whole]
    t = strength(over)
    drop = float(1 - (path / np.maximum.accumulate(path)).min())
    double, later, without = trade(p, usual, may, a, b, 2 * COST)["path"], trade(p, *signal(p, 1), a, b)["path"], trade(p, usual, fewer, a, b)["path"]
    luck = np.array([blind(p, usual, may, a, b, n) for n in range(GUESSERS)])
    marks = {"3 points above bills": np.expm1(total(over) / years) >= 0.03, "years": min(grown) > 0 and sum(beat) >= 3, "t": t > 3, "worst drop": drop <= 0.10, "double costs": excess(double) > 0,
             "without 3 best months": total(np.sort(over)[:-3]) > 0, "without 3 best coins": excess(without) > 0, "a day later": excess(later) > 0, "not luck": np.mean(luck >= path[-1]) <= 0.01}
    a_year = lambda q: q[-1] ** (1 / years) - 1
    text = (f"{a_year(path):+.1%} a year, {np.expm1(total(over) / years):+.1%} above bills (t {t:+.1f}), worst drop {drop:.1%}, {r['starts']} positions in {np.sum(r['earned'] != 0)} coins, {r['held']:.1f} held on "
            f"average, forced closings {r['forced']}\n  years: " + ", ".join(f"{y} {g:+.1%}" for y, g in zip(year, grown))
            + f"\n  a year with double costs {a_year(double):+.1%}, a day later {a_year(later):+.1%}, without {', '.join(p.names[best3])} {a_year(without):+.1%}, without the best 3 months above bills "
              f"{np.expm1(total(np.sort(over)[:-3]) / years):+.1%}\n  blind choosers: middle {np.median(luck) ** (1 / years) - 1:+.1%} a year, best 1% {np.quantile(luck, 0.99) ** (1 / years) - 1:+.1%}, as good {np.mean(luck >= path[-1]):.1%}")
    return marks, text


def main(option: str) -> None:
    if option not in ("", "--data", "--check"):
        raise SystemExit(f"unknown option {option}")
    p, (a, b) = load(), (number_of(START), number_of(END))
    if option == "--data":  # counts only, no profits
        usual, may = signal(p)
        for year in range(2021, 2025):
            d = slice(number_of(f"{year}-01-01"), number_of(f"{year}-12-31"))
            print(year, "coins that may be started, middle day", int(np.median(may[:, d].sum(0))), "| fee above 10% a year", int(np.median((may & (usual > IN))[:, d].sum(0))))
        gap = np.abs((p.spot[:, 1:] / p.spot[:, :-1]) / (p.future[:, 1:] / p.future[:, :-1]) - 1)[:, a : b - 1]
        odd = np.argwhere((gap > 0.10) & may[:, a : b - 1])
        print(f"days on which coin and futures moved more than 10% apart, tradable coins: {len(odd)} of {may[:, a:b].sum()}")
        print("  " + ", ".join(f"{p.names[k]} {np.datetime64(FIRST + a + int(t), 'D')} {gap[k, t]:.0%}" for k, t in odd[:40]))
        fees = np.abs(p.fee[:, a:b][may[:, a:b]])
        print("fees missing on tradable days", f"{np.isnan(fees).mean():.2%}", "| largest fee of one day", f"{np.nanmax(fees):.1%}", "| above 3% a day", int((fees > 0.03).sum()))
    elif option == "--check":  # the real prices, but no fees are paid: nothing may be earned
        usual, may = signal(p)
        free = Prices(**{**p.__dict__, "fee": np.zeros(p.fee.shape)})
        rng = np.random.default_rng(3)
        ends = [trade(free, np.where(np.isfinite(p.future), usual[rng.permutation(len(usual))], np.nan), may, a, b)["path"][-1] ** (365.25 / (b - a)) - 1 for _ in range(20)]
        print(f"no fees paid, blind choice: {np.mean(ends):+.1%} a year (from {min(ends):+.1%} to {max(ends):+.1%}), should be a small loss from costs and forced closings")
    else:
        marks, text = judge(p, a, b)
        print(f"STAGE 1: {text}\n  {'PASS' if all(marks.values()) else 'FAIL'} { {k: bool(v) for k, v in marks.items()} }")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "")
