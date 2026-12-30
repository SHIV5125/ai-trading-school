"""Several skills, one trader: shares out the money between skills by their risk, using only the past. Also answers two questions before anything is built:
is a test strong enough to see this skill, and how many modest skills make one good trader?

Run from backend: python -m research.one_trader                    how many skills are needed (made-up skills only)
                  python -m research.one_trader years 0.8          how many years a skill of this quality needs to be proven
                  python -m research.one_trader bets 0.30 150      the smallest profit that 150 separate bets with a scatter of 30% can show
Quality means the Sharpe ratio: profit of a year divided by its usual ups and downs. Good funds reach 0.5 to 1.
"""
import sys
from typing import NamedTuple

import numpy as np

SURE = 3 + 0.84  # t above 3, found in 80% of cases
YEAR = 252


class Pace(NamedTuple):
    """How often there is a result, how often the money is shared out again, and how much of the past is used for it."""
    year: int
    step: int
    back: int
    least: int


DAILY, MONTHLY = Pace(YEAR, 21, 252, 60), Pace(12, 1, 36, 24)
RISK, COST = 0.10, 0.0015  # the ups and downs of a year that the trader aims at; what moving money between skills costs


def years_needed(quality: float) -> float:
    return (SURE / quality) ** 2


def smallest_profit(scatter: float, bets: int) -> float:
    return SURE * scatter / bets**0.5


def shares_of(past: np.ndarray, risk: float = RISK, pace: Pace = DAILY) -> np.ndarray:
    """How much of the money each skill gets, from its past days only (days x skills). The same risk for each, never more money than there is. New skills wait."""
    there = np.isfinite(past)
    known = there.sum(0) >= pace.least
    out = np.zeros(past.shape[1])
    if not known.any():
        return out
    part = np.nan_to_num(past[:, known])
    count = there[:, known].sum(0)
    swing = np.sqrt((part**2).sum(0) / count - (part.sum(0) / count) ** 2)
    wish = np.where(swing > 0, 1 / np.maximum(swing, 1e-9), 0.0)
    total = np.std(part @ wish, ddof=1) * pace.year**0.5  # of all of them together, so skills that move alike count as the risk they are
    if total > 0:
        wish *= risk / total
    out[known] = wish / max(1.0, wish.sum())
    return out


def one_account(skills: np.ndarray, risk: float = RISK, cost: float = COST, pace: Pace = DAILY) -> np.ndarray:
    """Daily results of the one trader. `skills` are the daily results of each skill after its own costs, not a number before it exists. Shares change once a month."""
    held, out, results = np.zeros(skills.shape[1]), np.zeros(len(skills)), np.nan_to_num(skills)
    for day in range(0, len(skills), pace.step):
        wanted = shares_of(skills[max(0, day - pace.back) : day], risk, pace) if day else held
        out[day : day + pace.step] = results[day : day + pace.step] @ wanted
        out[day] -= cost * np.abs(wanted - held).sum()
        held = wanted
    return out


def quality(results: np.ndarray, year: int = YEAR) -> float:
    return float(results.mean() / results.std() * year**0.5) if results.std() else 0.0


def worst_drop(daily: np.ndarray) -> float:
    path = np.cumprod(1 + daily)
    return float(1 - (path / np.maximum.accumulate(np.maximum(path, 1))).min())


def strength(results: np.ndarray, back: int) -> float:
    """t of the average. Good times follow good times, so neighbours count for less (Newey and West)."""
    rest, n = results - results.mean(), len(results)
    spread = rest @ rest + 2 * sum((1 - h / (back + 1)) * (rest[h:] @ rest[:-h]) for h in range(1, back + 1))
    return float(results.mean() / (spread / n / n) ** 0.5) if spread > 0 else 0.0


def judge(skills: np.ndarray, names: list[str], known_since: list[int], pace: Pace = MONTHLY, doubled: np.ndarray | None = None) -> tuple[dict[str, bool], str]:
    """The whole team as one trader. `skills`: results above bills after each skill's own costs. `known_since`: the first row after a skill was made public; everything before
    only measures its risk and is never counted as profit. `doubled`: the same skills with double costs. The marks are fixed in docs/findings.md, "The marks for a team of skills"."""
    start = max(sorted(known_since)[min(2, len(known_since) - 1)], pace.least)  # from here at least three skills are public
    allowed = np.array([[t >= since for since in known_since] for t in range(len(skills))])

    def account(which: list[int], source: np.ndarray, cost: float = COST) -> np.ndarray:
        held, out = np.zeros(len(which)), np.zeros(len(source))
        for t in range(start, len(source), pace.step):
            wanted = np.zeros(len(which))
            open_now = allowed[t, which]
            wanted[open_now] = shares_of(source[max(0, t - pace.back) : t][:, np.array(which)[open_now]], RISK, pace) if open_now.any() else 0
            out[t : t + pace.step] = np.nan_to_num(source[t : t + pace.step][:, which]) @ wanted
            out[t] -= cost * np.abs(wanted - held).sum()
            held = wanted
        return out[start:]

    everyone = list(range(len(names)))
    team, back = account(everyone, skills), max(1, pace.year // 2 if pace.year == 12 else 21)
    without = {names[k]: account([j for j in everyone if j != k], skills) for k in everyone}
    weakest = min(without, key=lambda n: strength(without[n], back))
    costly = account(everyone, skills if doubled is None else doubled, 2 * COST)
    years = [np.prod(1 + team[i : i + pace.year]) - 1 for i in range(0, len(team) - pace.year + 1, pace.year)]
    half, t = len(team) // 2, strength(team, back)
    marks = {"t above 3": t > 3, "both halves": team[:half].mean() > 0 and team[half:].mean() > 0, "worst drop at most 20%": worst_drop(team) <= 0.20, "at most 3 of 10 years lose": np.mean(np.array(years) < 0) <= 0.3,
             "without its best skill": strength(without[weakest], back) > 2, "double costs": costly.mean() > 0}
    text = (f"{len(team) / pace.year:.0f} years, {len(names)} skills: {(1 + team).prod() ** (pace.year / len(team)) - 1:+.1%} a year above bills, quality {quality(team, pace.year):.2f} (t {t:.1f}), worst drop {worst_drop(team):.0%}, "
            f"{np.mean(np.array(years) < 0):.0%} of the years lose\n  without {weakest}: quality {quality(without[weakest], pace.year):.2f} (t {strength(without[weakest], back):.1f}), double costs {quality(costly, pace.year):.2f}\n"
            f"  alone since known: " + ", ".join(f"{n} {quality(np.nan_to_num(skills[max(s, start):, k]), pace.year):.2f}" for k, (n, s) in enumerate(zip(names, known_since))))
    return {k: bool(v) for k, v in marks.items()}, text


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
