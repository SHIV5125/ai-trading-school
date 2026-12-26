"""Trains several independent schools and joins their champions into one council.

Run: python -m app.training.train
     python -m app.training.train --interval 1h --coins 24 --name "Council 1h"

It shares nothing with live trading except the engine, and runs at low priority so live traders come first.
"""
import argparse
import ctypes
import os
import sys
import time

import numba
import numpy as np

from app.database.connection import Session
from app.database.tables import Brain
from app.market_data.binance import INTERVALS
from app.market_data.coins import TRAINING_SYMBOLS
from app.traders.brain import STYLES
from app.training.evolve import SchoolSettings, run_school
from app.training.exam import live_pair, take_exam
from app.training.lessons import PICKING_ENDS, PRACTICE_ENDS, build_lessons, rules_for


BELOW_NORMAL = 0x4000


def run_at_low_priority() -> None:
    if sys.platform == "win32":
        kernel = ctypes.windll.kernel32
        kernel.GetCurrentProcess.restype = ctypes.c_void_p
        kernel.SetPriorityClass(ctypes.c_void_p(kernel.GetCurrentProcess()), BELOW_NORMAL)


def cores_to_use() -> int:
    """Every core on GitHub's computers, two fewer on this PC so it stays usable."""
    cores = os.cpu_count() or 1
    return cores if os.environ.get("CI") else max(1, cores - 2)


def main() -> None:
    options = argparse.ArgumentParser()
    options.add_argument("--schools-per-style", type=int, default=2)
    options.add_argument("--generations", type=int, default=SchoolSettings().generations)
    options.add_argument("--name", default="Council")
    options.add_argument("--interval", choices=INTERVALS, default="4h")
    options.add_argument("--coins", type=int, default=len(TRAINING_SYMBOLS), help="only the first N listed on Binance")
    chosen = options.parse_args()
    run_at_low_priority()
    symbols, rules = TRAINING_SYMBOLS[: chosen.coins], rules_for(chosen.interval)
    numba.set_num_threads(cores_to_use())
    settings = SchoolSettings(generations=chosen.generations)

    began = time.perf_counter()
    clock = lambda: f"[{time.perf_counter() - began:5.0f}s]"  # noqa: E731
    lessons = build_lessons(symbols, chosen.interval)
    print(clock(), f"{len(lessons.time):,} candles | practice {len(lessons.practice)}, picking {len(lessons.picking)}, "
          f"exam {len(lessons.exam)} coin histories", flush=True)

    members = []
    for number in range(chosen.schools_per_style):
        for position, style in enumerate(STYLES):
            seed = 100 * (number + 1) + position

            def report(generation: int, practice: float, picking: float) -> None:
                if generation % 15 == 0:
                    print(clock(), f"{style}-{number + 1} generation {generation}: practice {practice:.3f}, picking {picking:.3f}", flush=True)

            champion = run_school(style, seed, lessons, settings, report, rules)
            members.append({"style": style, "seed": seed, "generation": champion.generation,
                            "picking_score": champion.picking_score, "weights": champion.weights.tolist()})

    weights = np.array([m["weights"] for m in members])
    masks = np.array([STYLES[m["style"]].mask for m in members])
    pair = live_pair(chosen.interval)
    exam = take_exam(weights, masks, lessons, pair, rules)
    for m, w, mask in zip(members, weights, masks):
        m["exam"] = take_exam(w[None], mask[None], lessons, pair, rules)

    details = {"school": settings._asdict(), "symbols": symbols, "interval": chosen.interval, "practice_ends": PRACTICE_ENDS,
               "picking_ends": PICKING_ENDS, "candles": len(lessons.time)}
    with Session.begin() as db:
        brain = Brain(name=chosen.name, members=members, settings=details, exam=exam)
        db.add(brain)
        db.flush()
        print(clock(), f"saved as brain {brain.id}")

    for label, e in [(chosen.name, exam), *((f"{m['style']}-{m['seed']}", m["exam"]) for m in members)]:
        p, a = e["live_pair"], e["all_coins"]
        print(f"{label:16} BTC+ETH {p['return']:+7.1%} drop {p['worst_drop']:5.1%} trades {p['trades']:4} random {p['random_as_good']:4.0%}"
              f" | all coins avg {a['average_return']:+7.1%} median {a['median_return']:+7.1%} made money {a['made_money']:4.0%} beat holding {a['beat_holding']:4.0%}")
    print(f"buy and hold: BTC+ETH {exam['live_pair']['buy_and_hold']:+.1%}, all coins average {exam['all_coins']['average_buy_and_hold']:+.1%}")


if __name__ == "__main__":
    main()
