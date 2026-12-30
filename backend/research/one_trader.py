"""Several skills, one trader: shares out the money between skills by their risk, using only the past. Also answers two questions before anything is built:
is a test strong enough to see this skill, and how many modest skills make one good trader?

Run from backend: python -m research.one_trader                    how many skills are needed (made-up skills only)
                  python -m research.one_trader years 0.8          how many years a skill of this quality needs to be proven
                  python -m research.one_trader bets 0.30 150      the smallest profit that 150 separate bets with a scatter of 30% can show
Quality means the Sharpe ratio: profit of a year divided by its usual ups and downs. Good funds reach 0.5 to 1.
"""
import sys

import numpy as np

SURE = 3 + 0.84  # t above 3, found in 80% of cases
YEAR, MONTH, LOOK_BACK, LEAST = 252, 21, 252, 60
RISK, COST = 0.10, 0.0015  # the ups and downs of a year that the trader aims at; what moving money between skills costs


def years_needed(quality: float) -> float:
    return (SURE / quality) ** 2


def smallest_profit(scatter: float, bets: int) -> float:
    return SURE * scatter / bets**0.5


def shares_of(past: np.ndarray, risk: float = RISK) -> np.ndarray:
    """How much of the money each skill gets, from its past days only (days x skills). The same risk for each, never more money than there is. New skills wait."""
    there = np.isfinite(past)
    known = there.sum(0) >= LEAST
    out = np.zeros(past.shape[1])
    if not known.any():
        return out
    part = np.nan_to_num(past[:, known])
    count = there[:, known].sum(0)
    swing = np.sqrt((part**2).sum(0) / count - (part.sum(0) / count) ** 2)
    wish = np.where(swing > 0, 1 / np.maximum(swing, 1e-9), 0.0)
    total = np.sqrt(wish @ np.cov(part.T).reshape(len(wish), len(wish)) @ wish) * YEAR**0.5
    if total > 0:
        wish *= risk / total
    out[known] = wish / max(1.0, wish.sum())
    return out


def one_account(skills: np.ndarray, risk: float = RISK, cost: float = COST) -> np.ndarray:
    """Daily results of the one trader. `skills` are the daily results of each skill after its own costs, not a number before it exists. Shares change once a month."""
    held, out, results = np.zeros(skills.shape[1]), np.zeros(len(skills)), np.nan_to_num(skills)
    for day in range(0, len(skills), MONTH):
        wanted = shares_of(skills[max(0, day - LOOK_BACK) : day], risk) if day else held
        out[day : day + MONTH] = results[day : day + MONTH] @ wanted
        out[day] -= cost * np.abs(wanted - held).sum()
        held = wanted
    return out


def quality(daily: np.ndarray) -> float:
    return float(daily.mean() / daily.std() * YEAR**0.5) if daily.std() else 0.0


def worst_drop(daily: np.ndarray) -> float:
    path = np.cumprod(1 + daily)
    return float(1 - (path / np.maximum.accumulate(np.maximum(path, 1))).min())


def made_up(number: int, each: float, alike: float, years: int, luck: np.random.Generator) -> np.ndarray:
    """Daily results of skills with this quality that move together this much (0 to 1). One tenth ups and downs a year."""
    daily = 0.10 / YEAR**0.5
    common, own = luck.normal(size=(years * YEAR, 1)), luck.normal(size=(years * YEAR, number))
    return daily * (np.sqrt(alike) * common + np.sqrt(1 - alike) * own + each / YEAR**0.5)


def how_many() -> None:
    luck = np.random.default_rng(1)
    print("skills  quality of each  alike | the one trader: quality  losing years  worst drop in 10 years  years to prove it")
    for number, each, alike in ((1, 0.5, 0), (3, 0.5, 0), (5, 0.5, 0), (8, 0.5, 0), (5, 0.5, 0.3), (5, 0.3, 0), (5, 0.0, 0), (1, 1.0, 0), (3, 1.0, 0)):
        runs = [one_account(made_up(number, each, alike, 11, luck))[YEAR:] for _ in range(60)]  # the first year only measures the risk
        q = float(np.mean([quality(r) for r in runs]))
        losing = np.mean([np.prod(1 + r[y * YEAR : (y + 1) * YEAR]) < 1 for r in runs for y in range(10)])
        print(f"{number:6} {each:16.1f} {alike:6.0%} | {q:24.2f} {losing:13.0%} {np.median([worst_drop(r) for r in runs]):23.0%} {f'{years_needed(q):.0f}' if q > 0.1 else 'never':>19}")


def main(words: list[str]) -> None:
    if not words:
        how_many()
    elif words[0] == "years":
        print(f"{years_needed(float(words[1])):.0f} years")
    elif words[0] == "bets":
        print(f"{smallest_profit(float(words[1]), int(words[2])):.1%} per bet")
    else:
        raise SystemExit(__doc__)


if __name__ == "__main__":
    main(sys.argv[1:])
