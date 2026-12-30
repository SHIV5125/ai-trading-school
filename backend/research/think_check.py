"""Why did every decision of the thinking trader fail (30 December 2026)? Shows where its answers end, and tries it in two steps: think first, then fill in the form.

Only a check of the technique, no pass mark and nothing about skill. Run on a graphics card: python -m research.think_check ADDRESS...  (one Ollama per card)
"""
import asyncio
import os
import subprocess
import sys
import time

import httpx
from pydantic import ValidationError

from app.analyst.careful import CONTEXT, LONGER, ONCE_A_DAY, OWN_REASONS, WHOLE_REASON, form, unfitting
from app.analyst.model import OLLAMA, THOUGHTS, think_over
from app.config import settings
from research.reading_test import cases

MODEL, THEN = "qwen3.5:9b", 3000  # tokens it could think when all 16 failed


async def call(messages: list[dict], length: int, think: bool, sheet: dict | None = None, context: int = CONTEXT) -> dict:
    async with httpx.AsyncClient(timeout=1200) as client:
        reply = await client.post(f"{OLLAMA}/api/chat", json={"model": MODEL, "stream": False, "think": think, "messages": messages, "keep_alive": "1h", **({"format": sheet} if sheet else {}),
                                                               "options": {"temperature": 0, "seed": 1, "num_ctx": context, "num_predict": length}})
    return reply.raise_for_status().json()


def judge(text: str, sheet, truth: dict[str, str]) -> str:
    try:
        answer = sheet.model_validate_json(text)
    except ValidationError:
        return f"UNREADABLE, {len(text)} letters, ends with {text[-60:]!r}"
    if any(getattr(answer, f"{s}_now") != truth[s] for s in settings.symbols):
        return "readable, wrong about its account"
    return f"readable, but {unfitting(answer)}" if unfitting(answer) else "GOOD"


async def one(number: int, case: dict) -> None:
    truth = dict(zip(settings.symbols, (case["truth"]["bitcoin"], case["truth"]["ethereum"])))
    sheet, talk = form(truth, True), [{"role": "system", "content": ONCE_A_DAY.replace(WHOLE_REASON, OWN_REASONS)}, {"role": "user", "content": case["question"]}]
    for name, thoughts, context in (("as built", THEN, CONTEXT), ("twice the room", 2 * THEN, 2 * CONTEXT)):
        began = time.time()
        full = await call(talk, thoughts + LONGER, True, sheet.model_json_schema(), context)
        said = full["message"]
        print(f"case {number}, {name}: question {full.get('prompt_eval_count')} tokens, wrote {full['eval_count']}, stopped by {full.get('done_reason')}, thoughts {len(said.get('thinking') or '')} letters, "
              f"{time.time() - began:.0f} s: {judge(said['content'], sheet, truth)}", flush=True)
    began = time.time()
    longer = await think_over(MODEL, talk, CONTEXT)
    middle = time.time()
    second = await call(longer, LONGER, False, sheet.model_json_schema())
    print(f"case {number}, repaired, at most {THOUGHTS} tokens: thought {len(longer[-2]['content'])} letters in {middle - began:.0f} s, question with thoughts {second.get('prompt_eval_count')} tokens, "
          f"form in {time.time() - middle:.0f} s: {judge(second['message']['content'], sheet, truth)}\n   thoughts end with: {longer[-2]['content'][-200:]!r}", flush=True)


async def cases_of_one_card(numbers: list[int]) -> None:
    for number in numbers:
        await one(number, cases()[::6][number])


def main(addresses: list[str]) -> None:
    """One program for each card, because OLLAMA_URL counts for a whole program."""
    httpx.post(f"{addresses[0]}/api/pull", json={"model": MODEL, "stream": False}, timeout=3600).raise_for_status()
    cards = [subprocess.Popen([sys.executable, "-W", "ignore", "-u", "-m", "research.think_check", "--cases", str(card), str(card + len(addresses))], env={**os.environ, "OLLAMA_URL": address})
             for card, address in enumerate(addresses)]
    if any([card.wait() for card in cards]):
        raise SystemExit("A card did not finish")


if __name__ == "__main__":
    asyncio.run(cases_of_one_card([int(n) for n in sys.argv[2:]])) if sys.argv[1] == "--cases" else main(sys.argv[1:])
