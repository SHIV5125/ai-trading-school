"""How long does an AI trader need when it may think before it answers, and is its answer still readable? 8 made-up accounts of research/reading_test.py, both models.

Only a measurement of speed, no pass mark: whether thinking makes better traders is decided at school (research/ai_school.py).
Run on GitHub (branch research/think_test, needs Ollama: OLLAMA)
"""
import asyncio
import json
import time
from pathlib import Path

import httpx

from app.analyst.careful import ONCE_A_DAY, ask_carefully
from app.analyst.model import OLLAMA
from app.config import settings
from research.reading_test import cases


async def main() -> None:
    results = {}
    for model in ("qwen3.5:9b", "qwen3.5:4b"):
        httpx.post(f"{OLLAMA}/api/pull", json={"model": model, "stream": False}, timeout=3600).raise_for_status()
        results[model] = []
        for case in cases()[::6]:
            began = time.time()
            try:
                reply, tries = await ask_carefully(model, case["question"], dict(zip(settings.symbols, (case["truth"]["bitcoin"], case["truth"]["ethereum"]))), ONCE_A_DAY, words=True, think=True)
                row = {"tries": tries, "reason": reply.reason, "choices": {s: getattr(reply, s).model_dump() for s in settings.symbols}}
            except (ValueError, httpx.HTTPError) as error:
                row = {"error": repr(error)[:300]}
            results[model].append({**row, "seconds": round(time.time() - began)})
            print(model, json.dumps(results[model][-1]), flush=True)
            Path("/tmp/results/think_test_answers.json").write_text(json.dumps(results, indent=1), encoding="utf-8")


if __name__ == "__main__":
    asyncio.run(main())
