"""Which form lets an AI trader say why it does something, so that words and decision fit without asking again? Three forms, 12 of the made-up accounts of
research/reading_test.py, one try each, only the larger model. A measurement for choosing the form, not an exam. The first form of `words` failed at school: the
model left out the sentence that had to end the reason (docs/findings.md, "The school of the AI traders").

Run on GitHub (branch research/form_test, needs Ollama: OLLAMA)
"""
import asyncio
import json
import re
import time
from pathlib import Path
from typing import Literal

import httpx
import numpy as np
from pydantic import Field, ValidationError, create_model

from app.analyst import careful
from app.analyst.model import OLLAMA, chat
from app.config import settings
from research.reading_test import cases
from research.words_test import LARGE, MEANS, announced

RULES = careful.ONCE_A_WEEK
EXAMPLES = careful.OWN_REASONS + """
   Examples of how such a reason ends: "..., and the trend is up, so I buy." "..., which speaks against it now, so I stay in cash." "..., and nothing has changed, so I keep it." "..., and the fall goes on, so I sell.\""""
SAY = """2. For each coin first "why": one or two short sentences in plain words for a beginner, using only facts given to you. Say what speaks for and against it and what weighs more.
3. Then "so": your decision for this coin. It must follow from what you just wrote. When you are not sure, do not trade."""
BOTH_SIDES = """2. For each coin first "speaks_for_owning": the strongest facts for owning it now, and "speaks_against_owning": the strongest facts against it. One short sentence each, using only facts given to you.
3. Then "so": your decision for this coin, after weighing both. When you are not sure, do not trade."""
WEIGH = {"A, sentence with examples": EXAMPLES, "B, reason and decision apart": SAY, "C, both sides, then the decision": BOTH_SIDES}


def form(name: str, truth: dict[str, str]):
    if name.startswith("A"):
        return careful.form(truth, words=True)
    said = {"why": (str, ...)} if name.startswith("B") else {"speaks_for_owning": (str, ...), "speaks_against_owning": (str, ...)}
    now, coins = {f"{s}_now": (Literal[careful.STATES], ...) for s in settings.symbols}, {}
    for s, state in truth.items():
        new = state == "not owned"
        choice = Literal["so I buy", "so I stay in cash"] if new else Literal["so I keep it", "so I sell"]
        coins[s] = (create_model(f"{'New' if new else 'Owned'}{s}", **said, so=(choice, ...), **({"percent": (int, Field(ge=0, le=50))} if new else {})), ...)
    return create_model("Form", **now, **coins)


def words_of(name: str, coin) -> str:
    """The reason without the decision, so that the judge sees whether it really leads there."""
    if name.startswith("C"):
        return f"For owning it: {coin.speaks_for_owning} Against owning it: {coin.speaks_against_owning}"
    return re.sub(r",?\s*so i (?:will )?(?:buy|stay in cash|keep(?: it)?|sell)[^.]*\.?\s*$", ".", coin.why, flags=re.IGNORECASE)


async def main() -> None:
    httpx.post(f"{OLLAMA}/api/pull", json={"model": LARGE, "stream": False}, timeout=3600).raise_for_status()
    rows = {name: [] for name in WEIGH}
    for case in cases()[::4]:
        truth = dict(zip(settings.symbols, (case["truth"]["bitcoin"], case["truth"]["ethereum"])))
        for name, text in WEIGH.items():
            sheet, began = form(name, truth), time.time()
            raw = await chat(LARGE, [{"role": "system", "content": RULES.replace(careful.WHOLE_REASON, text)}, {"role": "user", "content": case["question"]}],
                             sheet.model_json_schema(), careful.CONTEXT, answer_length=careful.LONGER)
            row = {"truth": case["truth"], "raw": raw, "seconds": round(time.time() - began, 1), "right": False}
            try:
                answer = sheet.model_validate_json(raw)
                coins = {s: getattr(answer, s) for s in settings.symbols}
                known = all(getattr(answer, f"{s}_now") == truth[s] for s in settings.symbols)
                fits = not careful.unfitting(answer) if name.startswith("A") else not any(c.so == "so I buy" and not c.percent for c in coins.values())
                did = {s: MEANS[c.action if name.startswith("A") else {v: k for k, v in careful.ENDINGS.items()}[c.so]] for s, c in coins.items()}
                row |= {"knows its account": known, "form fits": fits, "right": known and fits, "did": did,
                        "reason": " ".join(f"{careful.NAMES[s]}: {words_of(name, c)}" for s, c in coins.items())}
                row["announced"] = await announced(row)
            except ValidationError as error:
                row["error"] = str(error)[:200]
            rows[name].append(row)
        Path("/tmp/results/form_test_answers.json").write_text(json.dumps(rows, indent=1), encoding="utf-8")
    for name, some in rows.items():
        pairs = [(MEANS.get(r["announced"][s]), r["did"][s]) for r in some if "did" in r for s in settings.symbols]
        print(f"{name}: right at the only try {np.mean([r['right'] for r in some]):.0%}, readable {np.mean(['did' in r for r in some]):.0%}, against its own words {np.mean([bool(a) and a != d for a, d in pairs]):.0%} "
              f"of {len(pairs)}, no clear words {np.mean([not a for a, _ in pairs]):.0%}, trades {sum(d != 'wait' for _, d in pairs)}, {np.median([r['seconds'] for r in some]):.0f} seconds", flush=True)


if __name__ == "__main__":
    asyncio.run(main())
