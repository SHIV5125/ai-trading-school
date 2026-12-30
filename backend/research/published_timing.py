"""Five famous timing rules for share markets, judged only after they were published. Plan and marks: docs/findings.md, "Five famous timing rules".

Run from backend: python -m research.published_timing --check | --before (years before publication) | (nothing: the one judged run)
Data: Kenneth French's library, daily factor files in data/french.
"""
import re
import sys
import zipfile
from pathlib import Path

import numpy as np

from research.all_fees import strength

FOLDER = Path(__file__).parents[2] / "data" / "french"
MARKETS = {"USA": "F-F_Research_Data_Factors_daily", "Europe": "Europe_3_Factors_Daily", "Japan": "Japan_3_Factors_Daily", "Asia-Pacific": "Asia_Pacific_ex_Japan_3_Factors_Daily"}
COST, LEAST_T = 0.0005, 2.6


def load(name: str) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Days, and the daily change of all shares and of bonds."""
    with zipfile.ZipFile(FOLDER / f"{MARKETS[name]}_CSV.zip") as z:
        text = z.read(z.namelist()[0]).decode("latin-1")
    found = [r for r in re.findall(r"^\s*(\d{4})(\d\d)(\d\d)\s*,\s*([-\d.]+)\s*,[^,\n]*,[^,\n]*,\s*([-\d.]+)", text, re.M) if float(r[3]) > -99]
    bonds = np.array([float(r[4]) for r in found]) / 100
    return np.array([f"{a}-{b}-{c}" for a, b, c, *_ in found], dtype="datetime64[D]"), np.array([float(r[3]) for r in found]) / 100 + bonds, bonds


def blocks(days: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Number of the month of every day, and where each month begins (and the end)."""
    month = days.astype("datetime64[M]").astype(int)
    starts = np.flatnonzero(np.r_[True, np.diff(month) != 0])
    return month, np.r_[starts, len(days)]


def monthly(values: np.ndarray, starts: np.ndarray) -> np.ndarray:
    return np.array([np.prod(1 + values[a:b]) - 1 for a, b in zip(starts[:-1], starts[1:])])


def turn_of_month(days, shares, bonds):
    _, starts = blocks(days)
    part = np.zeros(len(days))
    for a, b in zip(starts[:-1], starts[1:]):
        part[a : min(a + 3, b)] = 1
        if b < len(days):
            part[b - 1] = 1
    return part


def winter(days, shares, bonds):
    return np.isin(days.astype("datetime64[M]").astype(int) % 12 + 1, (11, 12, 1, 2, 3, 4)).astype(float)


def by_month(days, choose):
    """`choose(m)` gives the part in shares during month m from what was known at the end of month m - 1."""
    _, starts = blocks(days)
    return np.concatenate([np.full(b - a, choose(m)) for m, (a, b) in enumerate(zip(starts[:-1], starts[1:]))])


def ten_months(days, shares, bonds):
    level = np.cumprod(1 + monthly(shares, blocks(days)[1]))
    return by_month(days, lambda m: float(m >= 10 and level[m - 1] > level[m - 10 : m].mean()))


def twelve_months(days, shares, bonds):
    starts = blocks(days)[1]
    a, b = np.log1p(monthly(shares, starts)), np.log1p(monthly(bonds, starts))
    return by_month(days, lambda m: float(m >= 12 and a[m - 12 : m].sum() > b[m - 12 : m].sum()))


def less_when_wild(days, shares, bonds):
    starts = blocks(days)[1]
    wild = np.array([np.var(shares[a:b]) if b - a > 5 else np.nan for a, b in zip(starts[:-1], starts[1:])])
    return by_month(days, lambda m: min(1.0, float(np.nanmedian(wild[:m]) / wild[m - 1])) if m >= 12 and wild[m - 1] > 0 else 0.0)


RULES = {"turn of the month": (turn_of_month, "2009-01"), "winter half": (winter, "2003-01"), "ten-month average": (ten_months, "2008-01"),
         "twelve-month trend": (twelve_months, "2013-01"), "less in wild months": (less_when_wild, "2018-01")}


def result(part, days, shares, bonds, cost=COST) -> tuple[np.ndarray, np.ndarray]:
    """Monthly change above bonds, of the rule after costs and of simply holding shares."""
    starts = blocks(days)[1]
    trades = np.abs(np.diff(np.r_[0.0, part]))
    mine = part * shares + (1 - part) * bonds - cost * trades
    free = monthly(bonds, starts)
    return monthly(mine, starts) - free, monthly(shares, starts) - free


def alpha(mine: np.ndarray, market: np.ndarray) -> np.ndarray:
    """What is left of every month after taking away the share of the market's change that the rule owned on average."""
    beta = np.cov(mine, market)[0, 1] / market.var(ddof=1)
    return mine - beta * market


def judge(rule, start: str, end: str, data: dict, cost: float = COST) -> dict:
    lefts, better, lines = [], 0, []
    for name, (days, shares, bonds) in data.items():
        mine, market = result(rule(days, shares, bonds), days, shares, bonds, cost)
        months = np.unique(days.astype("datetime64[M]"))
        inside = (months >= np.datetime64(start)) & (months <= np.datetime64(end))
        mine, market = mine[inside], market[inside]
        sharpe = lambda x: x.mean() / x.std(ddof=1) * 12**0.5
        better += sharpe(mine) > sharpe(market)
        lefts.append(alpha(mine, market))
        lines.append(f"{name} {sharpe(mine):.2f} against {sharpe(market):.2f}")
    together = np.mean(lefts, axis=0)
    return {"alpha": together.mean() * 12, "t": strength(together), "better": better, "trimmed": np.sort(together)[:-3].mean() * 12, "months": len(together), "text": ", ".join(lines)}


def show(name: str, rule, start: str, end: str, data: dict) -> bool:
    r, double = judge(rule, start, end, data), judge(rule, start, end, data, 2 * COST)["alpha"]
    good = r["alpha"] > 0 and r["t"] > LEAST_T and r["better"] >= 3 and r["trimmed"] > 0 and double > 0
    print(f"{name}, {start} to {end}: {r['alpha']:+.1%} a year more than its share of the market (t {r['t']:+.2f}), without the best 3 months {r['trimmed']:+.1%}, double costs {double:+.1%}, "
          f"better Sharpe in {r['better']} of 4 -> {'PASS' if good else 'fail'}\n    {r['text']}")
    return good


def main(option: str) -> None:
    if option not in ("", "--check", "--before"):
        raise SystemExit(f"unknown option {option}")
    data = {name: load(name) for name in MARKETS}
    first = max(d[0][0] for d in data.values())
    data = {name: tuple(x[d[0] >= first] for x in d) for name, d in data.items()}
    if option == "--check":  # the same days in a new order: every link between one month and the next is gone
        luck, wrong, found = np.random.default_rng(4), {n: 0 for n in RULES}, 0
        for _ in range(200):
            order = {name: luck.permutation(len(d[0])) for name, d in data.items()}
            mixed = {name: (d[0], d[1][order[name]], d[2]) for name, d in data.items()}
            for n, (rule, start) in RULES.items():
                r = judge(rule, start, "2026-10", mixed)
                wrong[n] += r["t"] > LEAST_T and r["better"] >= 3 and r["trimmed"] > 0
            better = {name: (d[0], d[1] + 0.0008 * turn_of_month(*d), d[2]) for name, d in mixed.items()}
            found += judge(turn_of_month, "2009-01", "2026-10", better)["t"] > LEAST_T
        print("passes on mixed days (should be about 1% or less):", {n: f"{k / 200:.1%}" for n, k in wrong.items()}, f"| turn days made 0.08% better: found {found / 200:.0%}")
        return
    for name, (rule, start) in RULES.items():
        if option == "--before":
            show(name, rule, "1991-07", str(np.datetime64(start) - np.timedelta64(1, "M")), data)
        else:
            show(name, rule, start, "2026-10", data)


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "")
