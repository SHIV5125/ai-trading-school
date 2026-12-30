import asyncio
import json

from research import words_test as w


def row(did, said, tries=1):
    return {"tries": tries, "seconds": 9.0, "choices": dict(zip(w.settings.symbols, did)), "announced": dict(zip(w.settings.symbols, said))}


def test_choices_against_the_own_words_are_counted():
    found = w.measure([row(("buy", "wait"), ("stay in cash", "keep")), row(("buy", "sell"), ("buy", "unclear"))])
    assert found["choices against its own words"] == 0.25 and found["trades against its own words"] == 0.333 and found["words without a decision"] == 0.25 and not found["passed"]
    assert w.measure([row(("buy", "wait"), ("buy", "stay in cash"))])["passed"]
    blocked = w.measure([row(("buy", "wait"), ("buy", "keep")), row(("wait", "wait"), ("buy", "buy"), tries=0)])
    assert blocked["choices against its own words"] == 0 and blocked["not allowed to trade"] == 0.5


def test_the_judge_sees_the_words_but_never_the_choices(monkeypatch):
    seen = []

    async def chat(model, messages, form):
        seen.append((model, messages[1]["content"]))
        return json.dumps(dict(zip(w.settings.symbols, ("buy", "unclear"))))

    monkeypatch.setattr(w, "chat", chat)
    case = {**w.cases()[0], "reason": "I will wait.", "choices": {"BTCUSDT": "secret", "ETHUSDT": "secret"}}
    assert asyncio.run(w.announced(case)) == {"BTCUSDT": "buy", "ETHUSDT": "unclear"}
    assert seen[0][0] == w.LARGE and "I will wait." in seen[0][1] and "secret" not in seen[0][1]
