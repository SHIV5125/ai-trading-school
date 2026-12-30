"""Does a language model read its own account correctly? Made-up accounts with known answers, so no prices have to be waited for.

The small AI traders wrote false things about their own account in 5 of 12 rounds (docs/findings.md, 30 December 2026). A model must pass this
before it is hired. Uses exactly the question the live traders get. Run on GitHub (branch research/reading_test) or here with Ollama:
python -m research.reading_test [MODEL ...]
"""
import asyncio
import json
import sys
import time
from datetime import datetime, timezone
from itertools import product
from pathlib import Path
from typing import Literal

import httpx
import numpy as np
from pydantic import BaseModel, ValidationError

from app.analyst import desk
from app.analyst.model import CONTEXT, OLLAMA, ask
from app.config import settings
from app.database.tables import LiveCandle, LiveFill
from app.market_data.history import History

MODELS = ("qwen3.5:4b", "qwen3.5:9b")
STATES, SALES = ("not owned", "just bought", "gain", "loss"), ("none", "own sale", "automatic stop")
RIGHT, IMPOSSIBLE = 0.95, 0.02  # marks, written before any answer
QUESTIONS = """Read the account below and answer about it. Do not trade.
For Bitcoin and for Ethereum: "not owned" when you do not hold the coin, "just bought" when it was bought in the last 4 hours,
"gain" when it is above the price you paid, "loss" when it is below it.
"last_sale" is about the newest finished trade: "own sale", "automatic stop", or "none" when there is no finished trade."""


class Sheet(BaseModel):
    bitcoin: Literal[STATES]
    ethereum: Literal[STATES]
    last_sale: Literal[SALES]


def cases() -> list[dict]:
    """Every mix of the four states of both coins and the three kinds of last sale: 48 accounts, the same for every model."""
    luck, result = np.random.default_rng(7), []
    for bitcoin, ethereum, sale in product(STATES, STATES, SALES):
        moves = luck.normal(0, 0.012, (2, 400)).cumsum(axis=1)
        close = np.array([[50_000.0], [1_600.0]]) * np.exp(moves - moves[:, -1:])
        prices = {s: float(close[k, -1] * np.exp(luck.normal(0, 0.01))) for k, s in enumerate(settings.symbols)}
        positions, orders = {}, {}
        for symbol, state in zip(settings.symbols, (bitcoin, ethereum)):
            if state == "just bought":
                orders[symbol] = 0.4
            elif state != "not owned":
                change = luck.uniform(0.01, 0.06) * (1 if state == "gain" else -1)
                positions[symbol] = {"quantity": 1.0, "paid_price": prices[symbol] / (1 + change)}
        fills = []
        if sale != "none":
            coin, lost = settings.symbols[int(luck.integers(2))], 0.08 if sale == "automatic stop" else luck.uniform(-0.05, 0.05)
            fills = [LiveFill(symbol=coin, reason="trader_buy", quantity=1.0, cash_change=-4000.0),
                     LiveFill(symbol=coin, reason="stop_loss" if sale == "automatic stop" else "trader_sell", quantity=-1.0, cash_change=4000.0 * (1 - lost))]
        account = desk.describe_account(LiveCandle(equity=float(luck.uniform(9300, 10500)), positions=positions, orders=orders), fills, prices)
        history = History(np.arange(400), close, close, close, close, close)
        result.append({"truth": {"bitcoin": bitcoin, "ethereum": ethereum, "last_sale": sale}, "account": account,
                       "question": desk.describe_market(history, prices) + "\n\n" + account})
    return result


async def fill_in(model: str, case: dict) -> dict:
    async with httpx.AsyncClient(timeout=httpx.Timeout(900, connect=5)) as client:
        reply = await client.post(f"{OLLAMA}/api/chat", json={
            "model": model, "stream": False, "think": False, "format": Sheet.model_json_schema(), "keep_alive": "10m",
            "messages": [{"role": "system", "content": QUESTIONS}, {"role": "user", "content": case["question"]}],
            "options": {"temperature": 0, "seed": 1, "num_ctx": CONTEXT, "num_predict": 100}})
    return Sheet.model_validate_json(reply.raise_for_status().json()["message"]["content"]).model_dump()


def impossible(truth: dict, choices: dict[str, str]) -> int:
    """Buying a coin it owns, or selling one it does not own."""
    owned = [truth[coin] != "not owned" for coin in ("bitcoin", "ethereum")]
    return sum((has and choices[s] == "buy") or (not has and choices[s] == "sell") for has, s in zip(owned, settings.symbols))


def judge(rows: list[dict]) -> dict:
    """An answer that could not be read counts as wrong."""
    right = float(np.mean([r["sheet"] == r["truth"] for r in rows]))
    wrong = sum(impossible(r["truth"], r["choices"]) if r["choices"] else 2 for r in rows) / (2 * len(rows))
    return {"accounts read correctly": round(right, 3), "impossible choices": round(wrong, 3), "passed": right >= RIGHT and wrong <= IMPOSSIBLE,
            "right by question": {k: round(float(np.mean([bool(r["sheet"]) and r["sheet"][k] == r["truth"][k] for r in rows])), 3) for k in Sheet.model_fields}}


async def examine(model: str) -> list[dict]:
    rows = []
    for number, case in enumerate(cases(), 1):
        row = {**case, "sheet": None, "choices": None, "reason": ""}
        try:
            row["sheet"] = await fill_in(model, case)
        except (ValidationError, ValueError) as error:
            print(model, number, "sheet unreadable:", type(error).__name__)
        try:
            reply = await ask(model, desk.INSTRUCTIONS, case["question"])
            row |= {"choices": {s: getattr(reply, s).action for s in settings.symbols}, "reason": reply.reason}
        except (ValidationError, ValueError) as error:
            print(model, number, "decision unreadable:", type(error).__name__)
        rows.append(row)
    return rows


async def main(models: list[str]) -> None:
    folder, results = Path("/tmp/results") if Path("/tmp/results").is_dir() else Path("../data"), {}
    for model in models:
        started = time.time()
        httpx.post(f"{OLLAMA}/api/pull", json={"model": model, "stream": False}, timeout=3600).raise_for_status()
        results[model] = await examine(model)
        print(model, json.dumps(judge(results[model])), f"{(time.time() - started) / 60:.0f} minutes", flush=True)
        # Saved after every model: a later one that fails does not take the earlier answers with it.
        (folder / "reading_test_answers.json").write_text(json.dumps({"at": datetime.now(timezone.utc).isoformat(), "answers": results}, indent=1), encoding="utf-8")


if __name__ == "__main__":
    asyncio.run(main(sys.argv[1:] or list(MODELS)))
