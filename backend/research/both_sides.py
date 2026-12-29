"""The learner for all coins, buying its best coins and betting against its worst. Rules in docs/findings.md ("The same learner, betting on both sides").

Run from backend: python -m research.both_sides --check    checks only, shows no result
                  python -m research.both_sides            stage 1: the old years, which can only stop the idea
Needs data/daily_all.npz and data/daily_futures.npz.
"""
import sys
from concurrent.futures import ProcessPoolExecutor
from functools import lru_cache

import numpy as np

from research import all_futures
from research.big_learner import BEGIN, BLOCK, GUESSERS, LEAST_COINS, PICKS, WEEK, blind, earned, learn, ranks, signals, skill, usable
from research.big_learner import load as load_spot
from research.past_days import strength
from research.toolkit import FIRST

COST, LEAST_BOTH, LEAST_SHARPE, WORST_DROP, MOST_LUCKY = 0.0015, 60, 1.0, 0.25, 0.01


def fees_paid(fees: np.ndarray) -> np.ndarray:
    """What a buyer pays while holding from the next open to the open 7 days later. Below zero means that the buyer is paid."""
    known, out = np.nan_to_num(fees), np.zeros(fees.shape)
    for t in range(fees.shape[1] - WEEK):
        out[:, t] = known[:, t + 1 : t + WEEK + 1].sum(1)
    return out


@lru_cache(1)
def load() -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """Which coins can be chosen, what their futures changed, the fees of a buyer, and the days that count."""
    data = np.load(all_futures.FILE)
    d = {k: data[k] for k in ("open", "close", "fees")}
    gains = earned(d)
    use = load_spot()[1] & np.isfinite(d["close"])
    days = np.array([t for t in range(BEGIN, use.shape[1]) if (use[:, t] & np.isfinite(gains[:, t])).sum() >= LEAST_BOTH])
    return use, gains, fees_paid(d["fees"]), days[: len(days) // WEEK * WEEK]


def trade(votes: np.ndarray, use: np.ndarray, gains: np.ndarray, fees: np.ndarray, days: np.ndarray, cost: float = COST) -> np.ndarray:
    """Money after each week, starting from 1. Half of it buys the best coins, half bets against the worst, in 7 parts that trade on different days."""
    rounds = len(days) // WEEK
    money = np.ones((WEEK, rounds + 1))
    for part in range(WEEK):
        had = np.zeros(len(use))
        for r in range(rounds):
            d = days[r * WEEK + part]
            rows = np.flatnonzero(use[:, d] & np.isfinite(gains[:, d]))
            order = rows[np.argsort(votes[rows, d], kind="stable")]
            want = np.zeros(len(use))
            want[order[-PICKS:]], want[order[:PICKS]] = 0.5 / PICKS, -0.5 / PICKS
            change = np.nan_to_num(gains[:, d])
            grown = 1 + (want * (change - fees[:, d])).sum()
            money[part, r + 1] = money[part, r] * (1 - cost * np.abs(want - had).sum()) * grown
            had = want * (1 + change) / grown
        money[part, -1] *= 1 - cost
    return money.mean(0)


def sharpe(money: np.ndarray) -> float:
    change = np.diff(money) / money[:-1]
    return float(change.mean() / change.std(ddof=1) * np.sqrt(365 / WEEK))


def worst_drop(money: np.ndarray) -> float:
    return float(1 - (money / np.maximum.accumulate(money)).min())


def by_period(money: np.ndarray, days: np.ndarray, letters: int) -> dict[str, float]:
    """Profit in each year (4 letters of the date) or month (7). A week belongs to the period in which it began."""
    names = np.array([str(np.datetime64(FIRST + int(d), "D"))[:letters] for d in days[::WEEK]])
    change = np.diff(np.log(money))
    return {str(n): float(np.expm1(change[names == n].sum())) for n in np.unique(names)}


def one_blind(number: int) -> float:
    use, gains, fees, days = load()
    return trade(blind(use, np.random.default_rng([8, number])), use, gains, fees, days)[-1] - 1


def report(name: str, votes: np.ndarray, use: np.ndarray, gains: np.ndarray, fees: np.ndarray, days: np.ndarray) -> dict:
    each, money = skill(votes, use, gains, days), trade(votes, use, gains, fees, days)
    double, years, months = trade(votes, use, gains, fees, days, 2 * COST)[-1] - 1, by_period(money, days, 4), by_period(money, days, 7)
    without = money[-1] / (1 + max(months.values())) - 1
    print(f"{name}: skill {each.mean():+.3f} (t {strength(list(each), BLOCK):+.1f}), {money[-1] - 1:+.0%} after costs and fees, Sharpe {sharpe(money):.2f}, worst drop {worst_drop(money):.0%}")
    print(f"    double costs {double:+.0%}, without its best month {without:+.0%}, years: " + ", ".join(f"{y} {v:+.0%}" for y, v in years.items()))
    return {"result": money[-1] - 1, "every year": min(years.values()) > 0, "sharpe": sharpe(money) >= LEAST_SHARPE, "worst drop": worst_drop(money) <= WORST_DROP,
            "double costs": double > 0, "without best month": without > 0}


def main() -> None:
    use, gains, fees, days = load()
    print(f"{len(days)} days from {np.datetime64(FIRST + int(days[0]), 'D')} to {np.datetime64(FIRST + int(days[-1]), 'D')}, {use[:, days].sum(0).min()} to {use[:, days].sum(0).max()} coins a day")
    with ProcessPoolExecutor(4) as pool:
        luck = np.array(list(pool.map(one_blind, range(GUESSERS), chunksize=25)))
    print(f"Blind learners after costs and fees: middle {np.median(luck):+.0%}, best 1% above {np.quantile(luck, 1 - MOST_LUCKY):+.0%}, above zero {np.mean(luck > 0):.0%}")
    if "--check" in sys.argv:
        return
    d, spot_use, spot_gains, _ = load_spot()
    kinds = signals(d)
    table = {n: ranks(v, spot_use) for n, v in kinds.items()}
    marks = report("LEARNER", learn(np.stack(list(table.values()), axis=-1), spot_use, spot_gains, BEGIN), use, gains, fees, days)
    lucky = float(np.mean(luck >= marks.pop("result")))
    marks["not luck"] = lucky <= MOST_LUCKY
    report("calm coins against wild coins (only to compare)", -table["range"], use, gains, fees, days)
    report("most movement per dollar, a rule without skill (only to compare)", table["moves per dollar"], use, gains, fees, days)
    print(f"{lucky:.1%} of blind learners earn as much as the learner")
    print("STAGE 1:", "MET, the exam may be opened once" if all(marks.values()) else "FAIL, the idea ends here", {k: bool(v) for k, v in marks.items()})


if __name__ == "__main__":
    main()
