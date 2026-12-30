"""Why did every decision of the thinking trader fail (30 December 2026)? Shows where its answers end, and tries it in two steps: think first, then fill in the form.

Only a check of the technique, no pass mark and nothing about skill. Run on a graphics card: python -m research.think_check ADDRESS...  (one Ollama per card)
"""
import asyncio
import sys
import time

import httpx
from pydantic import ValidationError

from app.analyst.careful import CONTEXT, LONGER, ONCE_A_DAY, OWN_REASONS, WHOLE_REASON, form, unfitting
from app.analyst.model import THOUGHTS
from app.config import settings
from research.reading_test import cases

MODEL = "qwen3.5:9b"


async def call(address: str, messages: list[dict], length: int, think: bool, sheet: dict | None = None, context: int = CONTEXT) -> dict:
    async with httpx.AsyncClient(timeout=1200) as client:
        reply = await client.post(f"{address}/api/chat", json={"model": MODEL, "stream": False, "think": think, "messages": messages, "keep_alive": "1h", **({"format": sheet} if sheet else {}),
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


async def one(address: str, number: int, case: dict) -> None:
    truth = dict(zip(settings.symbols, (case["truth"]["bitcoin"], case["truth"]["ethereum"])))
    sheet, talk = form(truth, True), [{"role": "system", "content": ONCE_A_DAY.replace(WHOLE_REASON, OWN_REASONS)}, {"role": "user", "content": case["question"]}]
    for name, thoughts, context in (("as built", THOUGHTS, CONTEXT), ("twice the room", 2 * THOUGHTS, 2 * CONTEXT)):
        began = time.time()
        full = await call(address, talk, thoughts + LONGER, True, sheet.model_json_schema(), context)
        said = full["message"]
        print(f"case {number}, {name}: question {full.get('prompt_eval_count')} tokens, wrote {full['eval_count']}, stopped by {full.get('done_reason')}, thoughts {len(said.get('thinking') or '')} letters, "
              f"{time.time() - began:.0f} s: {judge(said['content'], sheet, truth)}", flush=True)
    began = time.time()
    first = await call(address, talk, THOUGHTS, True)
    thoughts = (first["message"].get("thinking") or "") + "\n" + first["message"]["content"]
    second = await call(address, [*talk, {"role": "assistant", "content": thoughts.strip()}, {"role": "user", "content": "Time to decide. Fill in the form."}], LONGER, False, sheet.model_json_schema())
    print(f"case {number}, two steps: thoughts {first['eval_count']} tokens, stopped by {first.get('done_reason')}, second question {second.get('prompt_eval_count')} tokens, "
          f"{time.time() - began:.0f} s: {judge(second['message']['content'], sheet, truth)}\n   thoughts end with: {thoughts.strip()[-200:]!r}", flush=True)


async def main(addresses: list[str]) -> None:
    httpx.post(f"{addresses[0]}/api/pull", json={"model": MODEL, "stream": False}, timeout=3600).raise_for_status()
    chosen = list(enumerate(cases()[::6]))[:2 * len(addresses)]

    async def card(mine: list, address: str) -> None:
        for number, case in mine:
            await one(address, number, case)
    await asyncio.gather(*(card(chosen[i::len(addresses)], a) for i, a in enumerate(addresses)))


if __name__ == "__main__":
    asyncio.run(main(sys.argv[1:]))
