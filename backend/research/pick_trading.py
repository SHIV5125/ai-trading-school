"""Would the picks of an AI have earned money after costs? Rules in docs/findings.md ("Would the picks have earned money?").

Run from backend: python -m research.pick_trading FOLDER NAME day|week    only for an AI that passed (result.json in FOLDER)
                  python -m research.pick_trading FOLDER luck day|week    what blind guessers earn, without looking at any AI
"""
import json
import sys
from pathlib import Path

import numpy as np

from app.analyst.contest import PICKS
from research.past_days import WEEK, read

COST, GUESSERS = 0.0015, 1000  # for buying, and again for selling


def grow(gains: np.ndarray, parts: int, cost: float = COST) -> np.ndarray:
    """Money at the end of each round, starting from 1. `gains` has one number per day: the average change of what was bought that day.

    With 7 parts, each part buys on every seventh day, and the parts together are the account.
    """
    rounds = len(gains) // parts
    after = (1 + gains[: rounds * parts]) * (1 - cost) / (1 + cost)
    return np.cumprod(after.reshape(rounds, parts), axis=0).mean(axis=1)


def worst_drop(money: np.ndarray) -> float:
    path = np.r_[1.0, money]
    return float(1 - (path / np.maximum.accumulate(path)).min())


def best(liking: np.ndarray, changes: np.ndarray) -> np.ndarray:
    """The average change of the 5 most liked coins of every group, for each day."""
    return np.take_along_axis(changes, np.argsort(liking)[..., -PICKS:], -1).mean((1, 2))


def load(folder: Path, held: str) -> tuple[list[dict], np.ndarray, np.ndarray, np.ndarray]:
    """Questions, changes of every coin (days, groups, coins), the number of each coin, and the changes of Bitcoin."""
    answers = {a["date"]: a["changes"] for a in read(folder, "answers_week" if held == "week" else "answers")}
    days = [q for q in read(folder, "questions") if q["date"] in answers]
    number = {c: k for k, c in enumerate(sorted({c for q in days for c in q["facts"]}))}
    table = lambda value: np.array([[[value(q, c) for c in g] for g in q["groups"]] for q in days])
    return days, table(lambda q, c: answers[q["date"]][c]), table(lambda q, c: number[c]), np.array([answers[q["date"]]["BTC"] for q in days])


def luck(changes: np.ndarray, coins: np.ndarray, parts: int) -> np.ndarray:
    rng = np.random.default_rng(0)
    return np.array([grow(best(rng.normal(size=changes.shape) + (k % 2) * 2 * rng.normal(size=coins.max() + 1)[coins], changes), parts)[-1] - 1 for k in range(GUESSERS)])


def holding(changes: np.ndarray, parts: int) -> float:
    """Bought once and kept: costs are paid only at the beginning and at the end."""
    return float((np.prod(1 + changes[: len(changes) // parts * parts].reshape(-1, parts), axis=0)).mean() * (1 - COST) / (1 + COST) - 1)


def main(folder: Path, name: str, held: str) -> None:
    parts = WEEK if held == "week" else 1
    if name != "luck":
        file = folder / "result.json"
        verdict = json.loads(file.read_text(encoding="utf-8"))[name] if file.exists() else {}
        if not (verdict.get("week", {}) if held == "week" else verdict).get("passed"):
            raise SystemExit(f"{name} has not passed when held for a {held}. The plan allows no trading test.")
    days, changes, coins, bitcoin = load(folder, held)
    guessers, all_coins, hold = luck(changes, coins, parts), grow(changes.mean((1, 2)), parts)[-1] - 1, holding(bitcoin, parts)
    print(f"Held for a {held}, {len(days)} days. Holding Bitcoin {hold:+.1%}, all 160 coins {all_coins:+.1%} after costs")
    print(f"Blind guessers after costs: middle {np.median(guessers):+.1%}, best 1% above {np.quantile(guessers, 0.99):+.1%}, above zero {np.mean(guessers > 0):.1%}")
    if name == "luck":
        return
    picks = [json.loads((folder / "picks" / name / f"{q['date']}.json").read_text(encoding="utf-8"))["picks"] for q in days]
    chosen = np.array([np.mean([answer for g, row in zip(q["groups"], day) for c, answer in zip(g, row) if p[c] > 0] or [0.0]) for q, p, day in zip(days, picks, changes)])
    money, double = grow(chosen, parts), grow(chosen, parts, 2 * COST)[-1] - 1
    earned = money[-1] - 1
    marks = {"above zero": earned > 0, "beats Bitcoin and all coins": earned > max(hold, all_coins), "not luck": np.mean(guessers >= earned) <= 0.01, "double costs": double > 0}
    print(f"{name}: {earned:+.1%} after costs, {double:+.1%} with double costs, worst drop {worst_drop(money):.0%}, {np.mean(guessers >= earned):.1%} of guessers earn as much")
    print("RESULT:", "PASS, next the untouched days" if all(marks.values()) else "FAIL", marks)


if __name__ == "__main__":
    if len(sys.argv) != 4 or sys.argv[3] not in ("day", "week"):
        raise SystemExit(__doc__)
    main(Path(sys.argv[1]), sys.argv[2], sys.argv[3])
