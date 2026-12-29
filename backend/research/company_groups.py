"""Do company accounts beat the market? 63 years of ready-made groups of US companies (Kenneth French's library).

Run from backend: python -m research.company_groups [--check | --exam]        plan and marks: docs/findings.md, "do company accounts beat the market"
"""
import sys
import zipfile
from pathlib import Path

import numpy as np

FOLDER = Path(__file__).parents[2] / "data" / "french"
FIFTHS = ["Lo 20", "Qnt 2", "Qnt 3", "Qnt 4", "Hi 20"]
CHOICE = {"BE-ME": "Hi 20", "E-P": "Hi 20", "CF-P": "Hi 20", "OP": "Hi 20", "INV": "Lo 20", "AC": "Lo 20", "NI": "< 0"}
COST = 0.005  # a year, for the team
PRACTICE, EXAM = (196307, 199412), (199501, 999912)


def table(name: str) -> tuple[list[str], dict[int, list[float]]]:
    """Column names and the rows of the first monthly table (weighted by company size), in parts of one."""
    with zipfile.ZipFile(FOLDER / f"{name}_CSV.zip") as z:
        lines = z.read(z.namelist()[0]).decode("latin-1").splitlines()
    head = next(k for k, line in enumerate(lines) if line.startswith(","))
    if name != "F-F_Research_Data_Factors":
        title = next(line for line in reversed(lines[:head]) if line.strip()).lower()
        assert "value weight" in title and "monthly" in title, title
    rows = {}
    for line in lines[head + 1 :]:
        parts = line.split(",")
        if len(parts[0].strip()) != 6 or not parts[0].strip().isdigit():
            break
        rows[int(parts[0])] = [float(p) / 100 if float(p) > -99 else np.nan for p in parts[1:]]
    return [c.strip() for c in lines[head].split(",")[1:]], rows


def load() -> tuple[np.ndarray, np.ndarray, list[np.ndarray], list[int]]:
    """Months, the market, for each table the groups a blind guesser could pick, and which of them is ours."""
    names, rows = table("F-F_Research_Data_Factors")
    months = np.array([m for m in rows if m >= PRACTICE[0]])
    market = np.array([rows[m][names.index("Mkt-RF")] + rows[m][names.index("RF")] for m in months])
    groups, ours = [], []
    for name, choice in CHOICE.items():
        names, rows = table(f"Portfolios_Formed_on_{name}")
        possible = [n for n in ("< 0", "ZERO") if name == "NI"] + FIFTHS
        groups.append(np.array([[rows[m][names.index(n)] for n in possible] for m in months]))
        ours.append(possible.index(choice))
    assert all(np.isfinite(g).all() for g in groups) and np.isfinite(market).all()
    return months, market, groups, ours


def team(months: np.ndarray, groups: list[np.ndarray], picks: np.ndarray, cost: float) -> np.ndarray:
    """Monthly results of teams with equal money in each table's picked group, equal again every July. `picks`: teams x tables."""
    results = np.stack([g[:, picks[:, k]].T for k, g in enumerate(groups)], axis=2)  # teams x months x tables
    money = np.full((len(picks), len(groups)), 1 / len(groups))
    out = np.empty((len(picks), len(months)))
    for t, month in enumerate(months):
        if month % 100 == 7:
            money = np.repeat(money.mean(axis=1, keepdims=True), len(groups), axis=1)
        before, money = money.sum(axis=1), money * (1 + results[:, t])
        out[:, t] = money.sum(axis=1) / before - 1 - cost / 12
    return out


def lead(mine: np.ndarray, market: np.ndarray) -> tuple[float, float]:
    """Ahead of the market a year (from the growth of the money), and the t of the monthly lead."""
    yearly = lambda r: np.exp(np.log1p(r).mean() * 12) - 1
    d = mine - market
    return yearly(mine) - yearly(market), d.mean() / d.std(ddof=1) * len(d) ** 0.5


def drop(r: np.ndarray) -> float:
    money = np.append(1.0, np.cumprod(1 + r))
    return float((1 - money / np.maximum.accumulate(money)).max())


def stage(months, market, groups, ours, exam: bool, show=print) -> bool:
    a, b = EXAM if exam else PRACTICE
    keep = (months >= a) & (months <= b)
    months, market, groups = months[keep], market[keep], [g[keep] for g in groups]
    mine = team(months, groups, np.array([ours]), COST)[0]
    ahead, t = lead(mine, market)
    marks = {"ahead by 1% a year": ahead >= 0.01, "t above 2": t > 2}
    text = f"{months[0]} to {months[-1]}: ahead {ahead:+.2%} a year, t {t:+.2f}, worst drop {drop(mine):.0%} (market {drop(market):.0%})"
    if exam:
        halves = [lead(mine[h], market[h])[0] for h in (months <= 201012, months > 201012)]
        double = lead(team(months, groups, np.array([ours]), 2 * COST)[0], market)[0]
        text += f"; halves {halves[0]:+.2%}, {halves[1]:+.2%}; double costs {double:+.2%}"
        marks |= {"both halves": min(halves) > 0, "drop": drop(mine) <= drop(market) + 0.05, "double costs": double > 0}
    else:
        blind = np.random.default_rng(1)
        picks = np.stack([blind.integers(0, g.shape[1], 10_000) for g in groups], axis=1)
        better = np.mean(np.log1p(team(months, groups, picks, COST)).mean(axis=1) >= np.log1p(mine).mean())
        text += f"; {better:.1%} of blind teams as good"
        marks["not luck"] = better <= 0.05
    show(text)
    show(("PASS " if all(marks.values()) else "FAIL ") + str({k: bool(v) for k, v in marks.items()}))
    return all(marks.values())


def made_up(months, market, ours, skill: float, seed: int) -> list[np.ndarray]:
    """Groups that move with the market plus noise of their own; ours earn `skill` a year more."""
    luck = np.random.default_rng(seed)
    own = luck.normal(0, 0.012, (len(months), 1))  # what our groups have in common
    out = []
    for name, mine in zip(CHOICE, ours):
        g = market[:, None] + luck.normal(0, 0.012, (len(months), 7 if name == "NI" else 5))
        g[:, mine] += own[:, 0] + skill / 12
        out.append(g)
    return out


def main(option: str) -> None:
    months, market, groups, ours = load()
    if option == "--check":
        for skill in (0.005, 0.015, 0.025, 0.035):  # the first only pays the costs
            passed = [(stage(months, market, g, ours, False, lambda _: None), stage(months, market, g, ours, True, lambda _: None)) for g in (made_up(months, market, ours, skill, s) for s in range(60))]
            print(f"made-up skill after costs {skill - COST:+.1%} a year: stage 1 passed {np.mean([a for a, _ in passed]):.0%}, both passed {np.mean([a and b for a, b in passed]):.0%}")
    elif option not in ("", "--exam"):
        raise SystemExit(f"unknown option {option}")
    elif stage(months, market, groups, ours, False) and option == "--exam":
        stage(months, market, groups, ours, True)


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "")
