"""The brain that evolves by itself. GitHub runs this every month; no person and no laptop is needed.

Run: python -m app.training.evolution --folder FOLDER

Each run does two things:
1. Grades every earlier council on the prices that came after it was trained, until the next council took over.
2. Trains a new council on all prices up to now, and saves it. It is graded next month.
The same councils keep two separate records: Bitcoin + Ethereum, and 20 coins with at most 10% in each.
A council file is saved before the prices it is graded on exist, so the record cannot be built by hindsight.
The rules for passing were fixed before the first run. Do not change them, or the record means nothing.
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
from app.training.evolve import SchoolSettings, run_school
from app.training.lessons import DAY, build_lessons
from app.training.replay import Market
from app.training.scoring import timing
from app.training.train import cores_to_use, run_at_low_priority

LEAST_DAYS, LEAST_TRADES, MOST_LUCKY = 182, 30, 0.01
MOST_LUCKY_TWENTY = 0.005  # stricter, because a second record is a second chance to be lucky
TWENTY_RULES = Rules(max_position=0.1)
TRAIN_EVERY = 20 * DAY  # a second run in the same month only grades
PICKING = 365 * DAY  # the newest year picks the champions, everything before it is practice
RANDOM_TRADERS = 500
# The 20 of our training coins with the most dollars traded over the 30 days before 27 December 2026.
# Never change this list: the second record would mean nothing.
TWENTY = (
    "BTCUSDT", "ETHUSDT", "ZECUSDT", "XRPUSDT", "BNBUSDT", "DOGEUSDT", "TRXUSDT",
    "LTCUSDT", "ADAUSDT", "LINKUSDT", "ALGOUSDT", "XLMUSDT", "HBARUSDT", "FETUSDT",
    "BCHUSDT", "DASHUSDT", "ETCUSDT", "ATOMUSDT", "KAVAUSDT", "STXUSDT",
)


def spans(trained_until: list[int], times: np.ndarray) -> list[tuple[int, int]]:
    """The candles each council trades: from the first it never saw, until the next council takes over."""
    starts = [int(np.searchsorted(times, t, side="right")) for t in trained_until]
    return list(zip(starts, [*starts[1:], len(times)]))


def judge(days: float, growth: float, trades: int, random_as_good: float, most_lucky: float = MOST_LUCKY) -> dict:
    """What is still missing before this counts as skill. An empty list means passed."""
    missing = []
    if days < LEAST_DAYS:
        missing.append(f"{LEAST_DAYS} days on unseen prices (has {days:.0f})")
    if trades < LEAST_TRADES:
        missing.append(f"{LEAST_TRADES} trades (has {trades})")
    if growth <= 0:
        missing.append("a profit after costs")
    if random_as_good > most_lucky:
        missing.append(f"at most {most_lucky:.1%} of random traders doing as well (now {random_as_good:.1%})")
    return {"passed": not missing, "missing": missing}


def grade(councils: list[dict], pair: Market, times: np.ndarray, rules: Rules, most_lucky: float = MOST_LUCKY) -> dict:
    parts = [(c, a, b) for c, (a, b) in zip(councils, spans([c["trained_until"] for c in councils], times)) if b - a > 1]
    rows = []
    for council, a, b in parts:
        weights = np.array([m["weights"] for m in council["members"]])
        masks = np.array([STYLES[m["style"]].mask for m in council["members"]])
        edge, growth, trades = timing(weights, masks, pair, rules, a, b)
        rows.append({"council": council["name"], "days": float(times[b - 1] - times[a]) / DAY, "return": float(np.expm1(growth)),
                     "growth": float(growth), "edge": float(edge), "trades": int(trades)})
    edge, lucky = sum(r["edge"] for r in rows), 1.0
    if rows:
        random, styles = np.random.default_rng(2026), list(STYLES.values())
        others = [sum(timing(brain, styles[n % len(styles)].mask[None], pair, rules, a, b)[0] for _, a, b in parts)
                  for n in range(RANDOM_TRADERS) for brain in [random.normal(0, 0.7, (1, WEIGHTS))]]
        lucky = float(np.mean(np.array(others) >= edge))
    growth, trades, days = sum(r["growth"] for r in rows), sum(r["trades"] for r in rows), sum(r["days"] for r in rows)
    return {"months": rows, "days": days, "return": float(np.expm1(growth)), "edge": edge, "trades": trades,
            "random_as_good": lucky, **judge(days, growth, trades, lucky, most_lucky)}


def section(title: str, record: dict) -> list[str]:
    lines = [f"## {title}", ""]
    lines.append("**It has passed every rule.** That is a reason to look closer, not to use real money yet." if record["passed"] else
                 "**No proven skill yet.** Still needed: " + "; ".join(record["missing"]) + ".")
    lines += ["", f"So far: {record['return']:+.1%} after costs, {record['trades']} trades, {record['days']:.0f} days.", "",
              "| Council | Days traded | Return after costs | Trades |", "|---|---|---|---|"]
    lines += [f"| {r['council']} | {r['days']:.0f} | {r['return']:+.1%} | {r['trades']} |" for r in record["months"]]
    return [*lines, ""]


def report(pair: dict, twenty: dict, councils: list[dict], now: datetime) -> str:
    """The page people read on GitHub."""
    return "\n".join([
        "# The evolving brain", "", f"Updated {now:%d %B %Y}. Fake money only. Everything here is made automatically, once a month.", "",
        *section("Trading Bitcoin and Ethereum", pair), *section(f"Trading {len(TWENTY)} coins", twenty),
        f"Newest council: {councils[-1]['name']}. It is graded on prices that did not exist when it was trained.", ""])


def market_of(symbols: tuple[str, ...]) -> tuple[Market, np.ndarray]:
    coins = load_history(symbols)
    return Market(coins.open, coins.low, coins.close, build_signals(coins.high, coins.close, coins.volume)), coins.time


def train(until: int, generations: int, rules: Rules) -> list[dict]:
    lessons = build_lessons(TRAINING_SYMBOLS, practice_ends=until - PICKING, picking_ends=until)
    school = SchoolSettings(generations=generations)
    seed = until // DAY  # different every month, and anyone can repeat it
    members = []
    for position, style in enumerate(STYLES):
        champion = run_school(style, seed + position, lessons, school, rules=rules, score="timing")
        members.append({"style": style, "weights": champion.weights.tolist(), "picking_score": float(champion.picking_score)})
        print(f"{style}: picking score {champion.picking_score:+.3f}", flush=True)
    return members


def main() -> None:
    options = argparse.ArgumentParser()
    options.add_argument("--folder", type=Path, required=True)
    options.add_argument("--generations", type=int, default=30)
    chosen = options.parse_args()
    run_at_low_priority()
    numba.set_num_threads(cores_to_use())
    folder = chosen.folder / "councils"
    folder.mkdir(parents=True, exist_ok=True)

    began, now, rules = time.perf_counter(), datetime.now(timezone.utc), Rules()
    pair, times = market_of(app_settings.symbols)
    newest = int(times[-1])
    if now.timestamp() * 1000 - newest > 2 * DAY:
        raise SystemExit("Prices are more than two days old. Nothing was graded or trained.")
    many, many_times = market_of(TWENTY)
    if newest - many_times[-1] > 2 * DAY:
        print("WARNING: one of the 20 coins stopped trading, so that record has stopped growing.")
    councils = [json.loads(p.read_text(encoding="utf-8")) for p in sorted(folder.glob("*.json"))]
    record = grade(councils, pair, times, rules)
    twenty = grade(councils, many, many_times, TWENTY_RULES, MOST_LUCKY_TWENTY)
    if not councils or newest - councils[-1]["trained_until"] >= TRAIN_EVERY:
        until = datetime.fromtimestamp(newest / 1000, timezone.utc)
        council = {"name": f"{until:%Y-%m-%d}", "trained_until": newest, "generations": chosen.generations, "members": train(newest + 1, chosen.generations, rules)}
        (folder / f"{council['name']}.json").write_text(json.dumps(council), encoding="utf-8")
        councils.append(council)
    (chosen.folder / "record.json").write_text(json.dumps({"updated": now.isoformat(), **record}, indent=1), encoding="utf-8")
    (chosen.folder / "record_20_coins.json").write_text(json.dumps({"updated": now.isoformat(), **twenty}, indent=1), encoding="utf-8")
    page = report(record, twenty, councils, now)
    (chosen.folder / "README.md").write_text(page, encoding="utf-8")
    print(page, f"\nfinished in {time.perf_counter() - began:.0f}s")


if __name__ == "__main__":
    main()
