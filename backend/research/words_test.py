"""Do the AI traders do what they say? The 48 made-up accounts of research/reading_test.py: first the answers they gave in the entrance exam, then the new form with one
reason per coin (app/analyst/careful.py, `words`). A judge, the larger model, reads only the reasons and says what they announce. It never sees the choices.

Plan and marks: docs/findings.md, "Do the AI traders do what they say?". Run on GitHub (branch research/words_test, needs Ollama: OLLAMA)
or, about ten times faster, on a graphics card, one model on each: OLLAMA_URL=... python -m research.words_test FOLDER MODEL
"""
import asyncio
import json
import re
import subprocess
import sys
import time
from pathlib import Path
from typing import Literal

import httpx
import numpy as np
from pydantic import ValidationError, create_model

from app.analyst import careful
from app.analyst.careful import ask_carefully
from app.analyst.model import OLLAMA
from app.config import settings
from research.big_model import THINKS_FIRST, chat
from research.reading_test import cases

SMALL, LARGE = "qwen3.5:4b", "qwen3.5:9b"
MISFITS, FIRST, LOCKED_OUT, SLOWEST = 0.03, 0.80, 0.05, 300  # marks, written before any answer
UNCLEAR = 0.5  # with more, the first mark rests on too few choices. Added on 30 December with the judge that no longer reads the decision itself
MEANS = {"buy": "buy", "sell": "sell", "keep": "wait", "stay in cash": "wait"}
JUDGE = """Somebody who trades Bitcoin (BTCUSDT) and Ethereum (ETHUSDT) wrote down the reason for their next step. Say for each coin what these words announce:
"buy", "sell", "keep" (they own it and hold on to it), "stay in cash" (they do not own it and do not buy, or wait), or "unclear" when the words do not say it.
Judge only the words, not whether the decision is good."""


def without_decision(reason: str) -> str:
    """The form makes every reason end with the decision ("so I buy"). A judge who reads that can never find a difference."""
    return re.sub(r",?\s*\bso i (?:will )?(?:buy|stay in cash|keep|sell)\b[^.]*", "", reason, flags=re.IGNORECASE)


def verdict(row: dict):
    """Only what is possible. Before, the judge said "sell" about coins that were not owned, in 5 of its 16 objections (30 December 2026)."""
    kinds = [Literal["buy", "stay in cash", "unclear"] if row["truth"][c] == "not owned" else Literal["keep", "sell", "unclear"] for c in ("bitcoin", "ethereum")]
    return create_model("Verdict", **{s: (kind, ...) for s, kind in zip(settings.symbols, kinds)})


async def announced(row: dict) -> dict[str, str]:
    owned = [c for c, state in zip(("Bitcoin", "Ethereum"), (row["truth"]["bitcoin"], row["truth"]["ethereum"])) if state != "not owned"]
    question = f"They own: {' and '.join(owned) or 'no coins'}.\nTheir words:\n{without_decision(row['reason'])}"
    try:
        form = verdict(row)
        found = form.model_validate_json(await chat(LARGE, [{"role": "system", "content": JUDGE}, {"role": "user", "content": question}], form.model_json_schema()))
    except (ValidationError, ValueError):
        return {s: "unclear" for s in settings.symbols}
    return {s: getattr(found, s) for s in settings.symbols}


def measure(rows: list[dict]) -> dict:
    """Rounds in which it was blocked say nothing about words and choices and are left out there."""
    pairs = [(MEANS.get(r["announced"][s]), r["choices"][s]) for r in rows if r["tries"] for s in settings.symbols]
    first, out, slowest = float(np.mean([r["tries"] == 1 for r in rows])), float(np.mean([r["tries"] == 0 for r in rows])), max(r["seconds"] for r in rows)
    misfits, unclear = float(np.mean([bool(said) and said != did for said, did in pairs])), float(np.mean([not said for said, _ in pairs]))
    trades = [(said, did) for said, did in pairs if did != "wait"]
    return {"choices against its own words": round(misfits, 3), "trades against its own words": round(float(np.mean([bool(said) and said != did for said, did in trades])), 3) if trades else None,
            "words without a decision": round(unclear, 3), "right at the first try": round(first, 3), "not allowed to trade": round(out, 3), "slowest decision, seconds": round(slowest),
            "trades": len(trades), "passed": bool(misfits <= MISFITS and unclear <= UNCLEAR and first >= FIRST and out <= LOCKED_OUT and slowest <= SLOWEST)}


async def new_answers(model: str) -> list[dict]:
    rows = []
    for case in cases():
        began = time.time()
        reply, tries = await ask_carefully(model, case["question"], dict(zip(settings.symbols, (case["truth"]["bitcoin"], case["truth"]["ethereum"]))), words=True)
        rows.append({**case, "tries": tries, "seconds": time.time() - began, "reason": reply.reason, "choices": {s: getattr(reply, s).action for s in settings.symbols},
                     "percent": {s: getattr(reply, s).percent for s in settings.symbols}})
    return rows


async def main() -> None:
    folder, only, results = Path(sys.argv[1] if len(sys.argv) > 1 else "/tmp/results"), sys.argv[2:], {}
    careful.chat = chat  # so that a model that has to think first can be asked too
    for model in dict.fromkeys((LARGE, *(only or [SMALL]))):
        httpx.post(f"{OLLAMA}/api/pull", json={"model": model, "stream": False}, timeout=3600).raise_for_status()
    subprocess.run(["git", "fetch", "-q", "--depth", "1", "origin", "+refs/heads/results/careful_test-12:refs/seen/exam"], check=False)
    old = subprocess.run(["git", "show", "refs/seen/exam:careful_test_answers.json"], capture_output=True, text=True, encoding="utf-8")
    exam = json.loads(old.stdout) if old.returncode == 0 else {}
    for name, model, rows in ((f"{LARGE}, new form", LARGE, None), (f"{LARGE}, old form", LARGE, exam.get(LARGE)), (f"{SMALL}, new form", SMALL, None), (f"{SMALL}, old form", SMALL, exam.get(SMALL)),
                              *((f"{m}, new form", m, None) for m in THINKS_FIRST if m in only)):
        if only and model not in only:
            continue
        rows = await new_answers(model) if rows is None and "new" in name else rows
        if not rows:
            print(name, "is missing", flush=True)
            continue
        for row in rows:
            row["announced"] = await announced(row)
        results[name] = rows
        print(name, json.dumps(measure(rows)), flush=True)
        (folder / f"words_test_answers{'-' + only[0].replace(':', '-') if only else ''}.json").write_text(json.dumps(results, indent=1), encoding="utf-8")


if __name__ == "__main__":
    asyncio.run(main())
