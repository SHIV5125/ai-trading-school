"""Did a trader at school choose the right days, or would its decisions have done as well on any others?

The exam says little about skill: 1 in 5 traders that decide by dice passes its money marks. Here a trader is compared with itself. What it bought and
sold in one part (24 days) is placed on the prices of another part, in all 720 orders of the 6 parts, with the live costs. How often it trades, how
much it buys and how long it holds stays the same. Only the link between what it saw and when it acted is cut. No AI is needed.
Its automatic sales are copied like its own, and no new ones are made. Copying only its orders doubled some purchases, and 15% instead of 5% of the
dice traders that buy often looked skilled.
Plan, written before the exam: docs/findings.md, "Right days or any days?".

Run from backend: python -m research.right_days FOLDER [practice|exam]       every version with whole parts in that folder
                  python -m research.right_days strength REPETITIONS day|week   which skill would this see? On practice days, with invented traders
                  python -m research.right_days dice SEED SECONDS               how often does it call a dice trader skilled? 5% is right
"""
import asyncio
import json
import sys
import time
from collections import defaultdict
from itertools import permutations
from pathlib import Path
from types import SimpleNamespace

import numpy as np

from app.engine.rules import Rules
from app.live.paper_trader import analyst_orders
from research import ai_school as school
from research.ai_school_check import random_trader

FEWEST_PARTS = 5  # 120 orders. With fewer, even the best trader could not be told from luck
RARE = 0.05
NOTHING_AUTOMATIC = Rules(stop_loss=1.0, cooldown_candles=0, max_drop=1.0, pause_candles=0)


def result_of(orders: np.ndarray, history, start: int, market, rules: Rules = NOTHING_AUTOMATIC) -> float:
    return float(school.follow(orders, market, start, len(history.time), rules, record=True).equity[-1]) / Rules().start_cash - 1


def really_done(orders: np.ndarray, history, start: int, market) -> np.ndarray:
    """What was bought and sold under the live rules, written as orders. An automatic sale becomes a sale at the next open."""
    fills, done = school.follow(orders, market, start, len(history.time), record=True).fills, np.zeros_like(orders)
    for candle, coin, quantity in zip(fills.candle, fills.coin, fills.quantity):
        if quantity > 0:
            done[coin, candle - 1] = orders[coin, candle - 1]
        else:
            done[coin, candle - 1 if orders[coin, candle - 1] < 0 else candle] = -1.0
    return done


def moved(orders: np.ndarray, start: int) -> np.ndarray:
    """The same orders on other days. Every part has the same length and begins at the same hour."""
    return np.concatenate([np.zeros((len(orders), start)), orders[:, start:]], axis=1)


def rank(orders: dict[tuple[int, int], np.ndarray], prices: dict) -> dict | None:
    """`orders`: part and pair -> what the trader ordered there. Pairs of the same part move together, because they rise and fall together."""
    pairs = sorted({pair for _, pair in prices})
    parts = [p for p in sorted({part for part, _ in orders}) if all((p, pair) in orders for pair in pairs)]
    if len(parts) < FEWEST_PARTS:
        return None
    orders = {key: really_done(o, *prices[key]) for key, o in orders.items()}
    table = np.array([[np.mean([result_of(moved(orders[mine, pair], prices[there, pair][1]), *prices[there, pair]) for pair in pairs]) for there in parts] for mine in parts])
    own = float(np.mean(np.diag(table)))
    others = np.array([np.mean(table[list(order), range(len(parts))]) for order in permutations(range(len(parts)))])
    return {"own days": round(own, 4), "any days": round(float(others.mean()), 4), "as good on other days": round(float(np.mean(others >= own - 1e-12)), 3), "parts": len(parts)}


async def all_prices(parts) -> dict:
    found = {(part, pair): await school.load(part, pair) for part in parts for pair in range(len(school.PAIRS))}
    return {key: (history, start, school.market_of(history)) for key, (history, start) in found.items()}


def orders_of(account: dict, history) -> np.ndarray:
    made = [SimpleNamespace(candle=school.datetime.fromisoformat(n["candle"]), choices=n["choices"]) for n in account["rounds"] if n["choices"]]
    return analyst_orders(made, history)


async def judge_folder(folder: Path, parts) -> dict[str, dict | None]:
    prices, found = await all_prices(parts), defaultdict(dict)
    for file in sorted(folder.glob("*.json")):
        name, part, pair = file.stem.rsplit("-", 2)
        history, start, market = prices[key := (int(part), int(pair))]
        account = json.loads(file.read_text(encoding="utf-8"))
        found[name][key] = orders = orders_of(account, history)
        if abs(result_of(orders, history, start, market, Rules()) - (account["equity"][-1] / Rules().start_cash - 1)) > 1e-6:
            raise RuntimeError(f"{file.stem}: its decisions do not lead to its account again")
    return {name: rank(orders, prices) for name, orders in found.items()}


def invented(luck: np.random.Generator, knows: float, prices: dict, every: int) -> dict:
    """Decides every `every` candles for each coin. With the chance `knows` it already sees how the price moves until its next decision, else it rolls dice."""
    made = {}
    for key, (history, start, _) in prices.items():
        orders = np.zeros((2, len(history.time)))
        for k in range(2):
            for i in range(start, len(history.time) - 1, every):
                rises = history.close[k, min(i + every, len(history.time) - 1)] > history.open[k, i + 1]
                wants = rises if luck.random() < knows else luck.random() < 0.5
                orders[k, i] = 0.4 if wants else -1.0
        made[key] = orders
    return made


async def strength(times: int, name: str) -> None:
    prices, every = await all_prices(school.PRACTICE), {"day": 6, "week": 42}[name]
    for knows in (0.1, 0.2, 0.3, 0.4):
        found = [rank(invented(np.random.default_rng([n, every, int(knows * 100)]), knows, prices, every), prices) for n in range(times)]
        seen, gain = np.mean([f["as good on other days"] <= RARE for f in found]), np.mean([f["own days"] - f["any days"] for f in found])
        print(f"once a {name}, sees the direction {0.5 + knows / 2:.0%} of the time: found in {seen:.0%} of {times}, worth {gain:+.1%} in 24 days", flush=True)


async def dice(seed: int, seconds: float) -> None:
    prices, ends, n = await all_prices(school.PRACTICE), time.monotonic() + seconds, 0
    found = defaultdict(list)
    while time.monotonic() < ends:
        for name, chances, kind in (("once a day", (0.05, 0.15), {}), ("once a week", (0.15, 0.3), {"weekly": True}), ("once a week, buys often", (0.5, 0.5), {"weekly": True})):
            orders = {}
            for key, (history, start, _) in prices.items():
                school.follow_rule = random_trader(np.random.default_rng([seed, n, *key]), *chances)
                orders[key] = orders_of(await school.live({"rule": True, "daily": True, **kind}, history, start), history)
            found[name].append(rank(orders, prices)["as good on other days"])
        n += 1
    for name, shares in found.items():
        print(f"{name}: {sum(s <= RARE for s in shares)} of {n} dice traders look skilled")


if __name__ == "__main__":
    if sys.argv[1] == "strength":
        asyncio.run(strength(int(sys.argv[2]), sys.argv[3]))
    elif sys.argv[1] == "dice":
        asyncio.run(dice(int(sys.argv[2]), float(sys.argv[3])))
    else:
        days = school.EXAM if sys.argv[2:3] == ["exam"] else school.PRACTICE
        for version, answer in asyncio.run(judge_folder(Path(sys.argv[1]), days)).items():
            print(f"{version}: " + (f"{answer['own days']:+.1%} on its own days, {answer['any days']:+.1%} on any days, as good on other days in {answer['as good on other days']:.0%} of the orders"
                                    if answer else f"needs {FEWEST_PARTS} whole parts"))
