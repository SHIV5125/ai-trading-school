"""The practice school: trains one group of traders after another, so the dashboard can show training as it happens.

Run: python -m app.training.practice            (until stopped)
     python -m app.training.practice --groups 4

It is for watching and for measuring how often training works. It never saves a brain and never hires anyone:
with enough groups, one will look good by luck, so the best group here must not be picked for trading.
It stops for the live traders' decisions, and when the charger is unplugged.
"""
import argparse
import json
import time
from datetime import datetime, timezone
from pathlib import Path

import numba
import numpy as np

from app.config import settings as app_settings
from app.live.power import read_power
from app.market_data.binance import INTERVALS
from app.market_data.coins import TRAINING_SYMBOLS
from app.traders.brain import STYLES
from app.training.evolve import SchoolSettings, run_school
from app.training.lessons import build_lessons
from app.training.train import run_at_low_priority

FOLDER = Path(__file__).parents[3] / "data" / "practice"
THREADS = 3  # of 8, to keep the laptop cool and usable
QUIET_BEFORE, QUIET_AFTER = 20 * 60, 3 * 60  # seconds around a decision, when the AI traders need this PC
LEAST_BATTERY = 50


def reason_to_wait(now: float, plugged_in: bool, percent: int | None) -> str | None:
    """decision, charger or battery, or None when it may train."""
    size = INTERVALS[app_settings.interval].total_seconds()
    passed = now % size
    if passed < QUIET_AFTER or size - passed < QUIET_BEFORE:
        return "decision"
    if not plugged_in:
        return "charger"
    return "battery" if percent is not None and percent < LEAST_BATTERY else None


def save(state: dict, folder: Path) -> None:
    """Written beside the old file and then swapped, so the dashboard never reads half a file."""
    draft = folder / "now.tmp"
    draft.write_text(json.dumps({**state, "updated": datetime.now(timezone.utc).isoformat()}), encoding="utf-8")
    for _ in range(20):
        try:
            draft.replace(folder / "now.json")
            return
        except PermissionError:  # Windows: the dashboard is reading it at this moment
            time.sleep(0.05)


def wait_until_free(state: dict, folder: Path) -> None:
    while reason := reason_to_wait(time.time(), *read_power()):
        save({**state, "waiting": reason}, folder)
        time.sleep(10)


def train_group(style: str, seed: int, lessons, school: SchoolSettings, folder: Path) -> dict:
    state = {"style": style, "seed": seed, "generations": school.generations, "traders": school.traders, "waiting": None, "history": []}

    def watch(generation: int, scores: np.ndarray, unseen: float | None) -> None:
        state["history"].append({"scores": [round(float(s), 3) for s in scores], "unseen": None if unseen is None else round(unseen, 4)})
        save(state, folder)
        wait_until_free(state, folder)

    wait_until_free(state, folder)
    run_school(style, seed, lessons, school, score="timing", watch=watch)
    last = state["history"][-1]
    result = {"at": datetime.now(timezone.utc).isoformat(), "style": style, "seed": seed, "practice": last["scores"][0], "unseen": last["unseen"]}
    with (folder / "finished.jsonl").open("a", encoding="utf-8") as out:
        out.write(json.dumps(result) + "\n")
    return result


def main() -> None:
    options = argparse.ArgumentParser()
    options.add_argument("--groups", type=int, default=0, help="stop after this many; 0 means never")
    chosen = options.parse_args()
    run_at_low_priority()
    numba.set_num_threads(THREADS)
    FOLDER.mkdir(parents=True, exist_ok=True)
    lessons, styles, done = build_lessons(TRAINING_SYMBOLS), list(STYLES), 0
    while not chosen.groups or done < chosen.groups:
        began = time.time()
        # The time as seed: a different group every time, and anyone can repeat one from its number.
        result = train_group(styles[done % len(styles)], int(began), lessons, SchoolSettings(), FOLDER)
        done += 1
        print(f"{result['style']}: practice {result['practice']:+.3f}, unseen {result['unseen']:+.3f}, {time.time() - began:.0f} s", flush=True)


if __name__ == "__main__":
    main()
