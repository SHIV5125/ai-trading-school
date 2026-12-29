"""The factory hires from 212 published signals.

Run from backend: python -m research.published_factory [--check | --exam]        plan and marks: docs/findings.md, "the factory hires from 212 published signals"
Data: data/published/fifths.npz, made by scripts that need pyarrow (backend/research/published_prepare.py).
"""
import sys
from pathlib import Path

import numba
import numpy as np

from research.company_groups import drop, lead, table

FILE = Path(__file__).parents[2] / "data" / "published" / "fifths.npz"
TEAM, ALIKE, RECORD = 20, 0.7, 120  # traders at most, how alike two may be, months of record needed
COST = 0.002  # for every buy and every sale
PRACTICE, EXAM = (199007, 200712), (200801, 999912)
HALVES = {PRACTICE: 199903, EXAM: 201612}


def load() -> dict:
    """`gross`: signals x months, the result of the good fifth. `traded`: part of it bought anew in a month (the same part is sold)."""
    with np.load(FILE) as z:
        d = {k: z[k] for k in z.files}
    names, rows = table("F-F_Research_Data_Factors")
    d["market"] = np.array([rows[m][names.index("Mkt-RF")] + rows[m][names.index("RF")] for m in d["months"].tolist()])
    return d


def hire(ahead: np.ndarray, published: np.ndarray, year: int, blind=None, size: int = 0) -> np.ndarray:
    """The team at the end of June of `year`. `ahead`: signals x the last 120 months, ahead of the market after costs. Blind teams are as big as ours."""
    can = np.flatnonzero((published < year) & np.isfinite(ahead).all(axis=1))
    if blind is not None:
        return blind.permutation(can)[:size]
    size = min(TEAM, len(can) // 2)
    a = ahead[can]
    score = a.mean(axis=1) / a.std(axis=1, ddof=1)
    alike = np.corrcoef(a)
    team: list[int] = []
    for k in np.argsort(-score, kind="stable"):
        if len(team) < size and all(alike[k, j] <= ALIKE for j in team):
            team.append(k)
    return can[team]


@numba.njit(cache=True)
def year_of(net: np.ndarray, team: np.ndarray) -> np.ndarray:
    """Twelve months with equal money at the start. A trader without a result (its fifth was empty) keeps its money that month."""
    money, out = np.full(len(team), 1 / len(team)), np.empty(net.shape[1])
    for t in range(net.shape[1]):
        before = money.sum()
        for k, who in enumerate(team):
            if np.isfinite(net[who, t]):
                money[k] *= 1 + net[who, t]
        out[t] = money.sum() / before - 1
    return out


def trade(d: dict, first: int, last: int, cost: float, blind=None, sizes=None) -> tuple[np.ndarray, np.ndarray, list]:
    """Months, monthly results of the hired teams after costs, and who was hired. Hiring always looks at the usual costs."""
    months, seen = d["months"], d["gross"] - 2 * COST * d["traded"] - d["market"]
    net = d["gross"] - 2 * cost * d["traded"]
    out, when, teams = [], [], []
    for t in np.flatnonzero(months % 100 == 7):
        if t < RECORD or months[t] + 100 <= first or months[t] > last:
            continue
        team = hire(seen[:, t - RECORD : t], d["published"], int(months[t] // 100), blind, sizes[len(teams)] if sizes else 0)
        out.append(year_of(net[:, t : t + 12], team.astype(np.int64)))
        if blind is None:  # new traders cost a sale and a purchase; blind teams get this for free, which makes them harder to beat
            out[-1][0] -= 2 * cost * (1 - np.isin(team, teams[-1][1]).mean() if teams else 1)
        teams.append((int(months[t]), team))
        when.append(months[t : t + 12])
    when, out = np.concatenate(when), np.concatenate(out)
    keep = (when >= first) & (when <= last)
    return when[keep], out[keep], teams


def stage(d: dict, exam: bool, blind_teams: int = 10_000, show=print, quick: bool = False) -> bool:
    period = EXAM if exam else PRACTICE
    when, mine, teams = trade(d, *period, COST)
    market = d["market"][np.isin(d["months"], when)]
    ahead, t = lead(mine, market)
    halves = [lead(mine[h], market[h])[0] for h in (when <= HALVES[period], when > HALVES[period])]
    marks = {"ahead by 1% a year": ahead >= 0.01, "t above 2": t > 2, "both halves": min(halves) > 0}
    text = f"{when[0]} to {when[-1]}: ahead {ahead:+.2%} a year, t {t:+.2f}, halves {halves[0]:+.2%} {halves[1]:+.2%}, worst drop {drop(mine):.0%} (market {drop(market):.0%}), teams of {len(teams[0][1])} to {len(teams[-1][1])}"
    if exam:
        double = lead(trade(d, *period, 2 * COST)[1], market)[0]
        text += f", double costs {double:+.2%}"
        marks |= {"drop": drop(mine) <= drop(market) + 0.05, "double costs": double > 0}
    if blind_teams and not (quick and not all(marks.values())):
        luck, sizes = np.random.default_rng(1), [len(team) for _, team in teams]
        growth = np.array([np.log1p(trade(d, *period, COST, luck, sizes)[1]).mean() for _ in range(blind_teams)])
        better = np.mean(growth >= np.log1p(mine).mean())
        text += f", {better:.1%} of blind teams as good (their middle {np.expm1(np.median(growth) * 12) - np.expm1(np.log1p(market).mean() * 12):+.2%})"
        if not exam:
            marks["not luck"] = better <= 0.05
    show(text)
    show(("PASS " if all(marks.values()) else "FAIL ") + str({k: bool(v) for k, v in marks.items()}))
    return all(marks.values())


def made_up(d: dict, skilled: float, skill: float, seed: int) -> dict:
    """The real market, publication years, gaps and trading, but results of our own making: `skilled` part of the signals are ahead by `skill` a year before costs."""
    luck = np.random.default_rng(seed)
    n, months = d["gross"].shape
    themes = luck.normal(0, 0.012, (8, months))[luck.integers(0, 8, n)]  # signals of one kind move together
    shared = luck.normal(0, 0.01, months)  # what all good fifths have in common against the market
    good = luck.random(n) < skilled
    gross = d["market"] + shared + themes + luck.normal(0, 0.008, (n, months)) + good[:, None] * skill / 12
    return d | {"gross": np.where(np.isfinite(d["gross"]), gross, np.nan)}


def main(option: str) -> None:
    d = load()
    if option == "--check":
        for skilled, skill, worlds in ((0, 0, 100), (0.3, 0.05, 30), (0.6, 0.03, 30), (0.6, 0.05, 30)):
            passed = [[stage(m, exam, 0 if exam else 200, lambda _: None, True) for exam in (False, True)] for m in (made_up(d, skilled, skill, s) for s in range(worlds))]
            print(f"{skilled:.0%} of the signals ahead by {skill:.0%} a year before costs: stage 1 passed {np.mean([a for a, _ in passed]):.0%}, both {np.mean([a and b for a, b in passed]):.0%}", flush=True)
    elif option not in ("", "--exam"):
        raise SystemExit(f"unknown option {option}")
    elif stage(d, False) and option == "--exam":
        stage(d, True)


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "")
