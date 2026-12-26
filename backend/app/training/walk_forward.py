"""Walk-forward test: train, trade the next six unseen months, move forward six months, train again.

Run: python -m app.training.walk_forward --score timing

Every window is traded by a council that never saw it, and later councils have learned from newer prices.
     python -m app.training.walk_forward --score timing --window 3   trains only that window (0 to 6)

Finished windows are saved, so an interrupted run continues where it stopped.
"""
import argparse
import json
import time
from datetime import datetime, timezone
from pathlib import Path

import numba
import numpy as np

from app.config import settings as app_settings
from app.engine.rules import Rules
from app.market_data.coins import TRAINING_SYMBOLS
from app.market_data.history import load_history
from app.traders.brain import STYLES, WEIGHTS
from app.traders.signals import build_signals
from app.training.evolve import SCORES, SchoolSettings, run_school
from app.training.lessons import PICKING_ENDS, build_lessons
from app.training.replay import Market
from app.training.scoring import timing
from app.training.train import cores_to_use, run_at_low_priority

FIRST_TEST = 2021, 8  # the seven windows end exactly where the exam period begins
WINDOWS = 7
RANDOM_TRADERS = 200


def month_start(year: int, month: int, add: int = 0) -> int:
    index = year * 12 + month - 1 + add
    return int(datetime(index // 12, index % 12 + 1, 11, tzinfo=timezone.utc).timestamp() * 1000)


def windows() -> list[tuple[int, int, int]]:
    """(practice ends, picking ends and trading starts, trading ends) in milliseconds."""
    return [tuple(month_start(*FIRST_TEST, add=6 * n + shift) for shift in (-12, 0, 6)) for n in range(WINDOWS)]


def summary(rows: np.ndarray) -> dict:
    """Joins windows. Each row is (edge, growth, trades)."""
    edge, growth, trades = rows.sum(axis=0)
    return {"edge": float(edge), "return": float(np.expm1(growth)), "trades": int(trades), "windows_with_edge": int((rows[:, 0] > 0).sum())}


def main() -> None:
    options = argparse.ArgumentParser()
    options.add_argument("--score", choices=SCORES, default="timing")
    options.add_argument("--schools-per-style", type=int, default=1)
    options.add_argument("--generations", type=int, default=30)
    options.add_argument("--window", type=int, choices=range(WINDOWS), help="train one window and stop")
    chosen = options.parse_args()
    run_at_low_priority()
    numba.set_num_threads(cores_to_use())
    assert windows()[-1][2] == PICKING_ENDS, "the exam period must stay unseen"

    folder = Path(__file__).parents[3] / "data" / "walk_forward"
    folder.mkdir(parents=True, exist_ok=True)
    settings, rules, began = SchoolSettings(generations=chosen.generations), Rules(), time.perf_counter()
    coins = load_history(app_settings.symbols)
    pair = Market(coins.open, coins.low, coins.close, build_signals(coins.high, coins.close, coins.volume))
    spans = [tuple(int(np.searchsorted(coins.time, t)) for t in w[1:]) for w in windows()]

    rows = []
    for number, (practice_ends, picking_ends, _) in enumerate(windows()):
        if chosen.window not in (None, number):
            continue
        saved = folder / f"{chosen.score}-{chosen.schools_per_style}x{chosen.generations}-{number}.json"
        if not saved.exists():
            lessons = build_lessons(TRAINING_SYMBOLS, practice_ends=practice_ends, picking_ends=picking_ends)
            members = [{"style": style, "weights": run_school(style, 100 * (school + 1) + position, lessons, settings, rules=rules,
                                                               score=chosen.score).weights.tolist()}
                       for school in range(chosen.schools_per_style) for position, style in enumerate(STYLES)]
            saved.write_text(json.dumps(members), encoding="utf-8")
        members = json.loads(saved.read_text(encoding="utf-8"))
        weights = np.array([m["weights"] for m in members])
        masks = np.array([STYLES[m["style"]].mask for m in members])
        rows.append(timing(weights, masks, pair, rules, *spans[number]))
        edge, growth, trades = rows[-1]
        print(f"[{time.perf_counter() - began:5.0f}s] {datetime.fromtimestamp(picking_ends / 1000, timezone.utc):%b %Y} + 6 months: "
              f"return {np.expm1(growth):+6.1%}, timing edge {edge:+.3f}, {trades} trades", flush=True)

    if chosen.window is not None:
        return
    total, random, styles = summary(np.array(rows)), np.random.default_rng(2026), list(STYLES.values())
    lucky = []
    for n in range(RANDOM_TRADERS):
        brain, mask = random.normal(0, 0.7, (1, WEIGHTS)), styles[n % len(styles)].mask[None]
        lucky.append(summary(np.array([timing(brain, mask, pair, rules, *span) for span in spans]))["edge"])
    total["random_as_good"] = float((np.array(lucky) >= total["edge"]).mean())
    print(chosen.score, json.dumps(total))


if __name__ == "__main__":
    main()
