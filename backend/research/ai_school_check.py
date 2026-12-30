"""How large must a difference between two AI traders be before the school (research/ai_school.py) can see it? Random traders on the practice days, no AI.

Run from backend: python -m research.ai_school_check [repetitions]
                  python -m research.ai_school_check exam [repetitions]    how often would dice pass the money marks of the exam?
"""
import asyncio
import sys

import numpy as np

from app.config import settings
from research import ai_school as school


def random_trader(luck: np.random.Generator, buys: float, sells: float):
    """Decides without looking, but as often as the live AI traders buy and sell."""
    def decide(known, prices, owned):
        def one(symbol):
            act = luck.random() < (sells if symbol in owned else buys)
            return {"action": ("sell" if symbol in owned else "buy") if act else "wait", "percent": 40 if act and symbol not in owned else 0}
        return {"owned": sorted(owned), "choices": {s: one(s) for s in settings.symbols}, "reason": "", "tries": 1, "seconds": 0.0}
    return decide


async def main(times: int) -> None:
    prices = {(part, pair): await school.load(part, pair) for pair in range(len(school.PAIRS)) for part in school.PRACTICE}

    async def account(seed: int, **kind) -> dict:
        found = {}
        for key, (history, start) in prices.items():
            school.follow_rule = random_trader(np.random.default_rng([seed, *key]), 0.35, 0.25)
            found[key] = await school.live({"rule": True, **kind}, history, start)
        return found

    same, rarely = [], []
    for n in range(times):
        often, other, daily = await account(3 * n), await account(3 * n + 1), await account(3 * n + 2, daily=True)
        same.append(school.compare(other, often))
        rarely.append(school.compare(daily, often))
        if n == 0:
            print("every 4 hours:", school.measure(often), "\nonce a day:", school.measure(daily), flush=True)
    for name, found in (("two traders without a difference", same), ("once a day against every 4 hours", rarely)):
        gap, t = np.array([f["a year"] for f in found]), np.array([f["t"] for f in found])
        print(f"{name}: {gap.mean():+.0%} a year, spread {gap.std(ddof=1):.0%}, t above 2 in {np.mean(t > 2):.0%}, above 3 in {np.mean(t > 3):.0%} of {times}", flush=True)


async def luck(times: int) -> None:
    """Marks 1, 4 and 5 for traders that decide by dice, once a day or once a week, as rarely as the versions with "does what it says" buy."""
    prices = {(part, pair): await school.load(part, pair) for pair in range(len(school.PAIRS)) for part in school.PRACTICE}
    real_rule = school.follow_rule

    async def account(seed: int, chances: tuple[float, float] | None, **kind) -> dict:
        found = {}
        for key, (history, start) in prices.items():
            school.follow_rule = random_trader(np.random.default_rng([seed, *key]), *chances) if chances else real_rule
            found[key] = await school.live({"rule": True, **kind}, history, start)
        return found

    rule, small = school.measure(await account(0, None, daily=True))["result"], await account(1, (0.35, 0.25))
    for name, chances, kind in (("once a day", (0.05, 0.15), {}), ("once a week", (0.15, 0.3), {"weekly": True}), ("once a week, buys often", (0.5, 0.5), {"weekly": True})):
        found = [await account(100 + n, chances, daily=True, **kind) for n in range(times)]
        results, clear = np.array([school.measure(f)["result"] for f in found]), np.array([school.compare(f, small)["t"] > 2 for f in found])
        print(f"{name}: {results.mean():+.1%} on average, {np.mean(clear):.0%} clearly beat the small one, {np.mean(results > rule):.0%} the rule, {np.mean(results > 0):.0%} make money, "
              f"all three {np.mean(clear & (results > rule) & (results > 0)):.0%} of {times}", flush=True)


if __name__ == "__main__":
    if sys.argv[1:2] == ["exam"]:
        asyncio.run(luck(int(sys.argv[2]) if len(sys.argv) > 2 else 20))
    else:
        asyncio.run(main(int(sys.argv[1]) if len(sys.argv) > 1 else 20))
