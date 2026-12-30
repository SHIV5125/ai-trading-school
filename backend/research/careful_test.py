"""The entrance exam of the careful AI trader: the 48 made-up accounts of research/reading_test.py, answered the way it decides live (app/analyst/careful.py).

Plan and marks: docs/findings.md, "The careful AI trader". Run on GitHub (branch research/careful_test, needs Ollama: OLLAMA) or: python -m research.careful_test [MODEL ...]
"""
import asyncio
import json
import sys
import time
from pathlib import Path

import httpx
import numpy as np

from app.analyst.careful import ask_carefully
from app.analyst.model import OLLAMA
from app.config import settings
from research.reading_test import MODELS, cases, impossible

FIRST, LOCKED_OUT, SLOWEST = 0.80, 0.05, 300  # marks, written before any answer; the last one is seconds for a whole decision


def judge(rows: list[dict]) -> dict:
    first, out = float(np.mean([r["tries"] == 1 for r in rows])), float(np.mean([r["tries"] == 0 for r in rows]))
    slowest = max(r["seconds"] for r in rows)
    return {"right at the first try": round(first, 3), "not allowed to trade": round(out, 3), "slowest decision, seconds": round(slowest), "middle, seconds": round(float(np.median([r["seconds"] for r in rows]))),
            "impossible choices": sum(impossible(r["truth"], r["choices"]) for r in rows), "passed": bool(first >= FIRST and out <= LOCKED_OUT and slowest <= SLOWEST),
            "choices": {a: sum(list(r["choices"].values()).count(a) for r in rows) for a in ("buy", "sell", "wait")}}


async def examine(model: str) -> list[dict]:
    rows = []
    for case in cases():
        started = time.time()
        reply, tries = await ask_carefully(model, case["question"], dict(zip(settings.symbols, (case["truth"]["bitcoin"], case["truth"]["ethereum"]))))
        rows.append({**case, "tries": tries, "seconds": time.time() - started, "reason": reply.reason, "choices": {s: getattr(reply, s).action for s in settings.symbols}})
    return rows


async def main(models: list[str]) -> None:
    folder, results = Path("/tmp/results") if Path("/tmp/results").is_dir() else Path("../data"), {}
    for model in models:
        httpx.post(f"{OLLAMA}/api/pull", json={"model": model, "stream": False}, timeout=3600).raise_for_status()
        results[model] = await examine(model)
        print(model, json.dumps(judge(results[model])), flush=True)
        (folder / "careful_test_answers.json").write_text(json.dumps(results, indent=1), encoding="utf-8")


if __name__ == "__main__":
    asyncio.run(main(sys.argv[1:] or list(MODELS[::-1])))
