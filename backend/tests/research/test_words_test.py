import asyncio
import json

from research import big_model
from research import words_test as w


def row(did, said, tries=1):
    return {"tries": tries, "seconds": 9.0, "choices": dict(zip(w.settings.symbols, did)), "announced": dict(zip(w.settings.symbols, said))}


def test_choices_against_the_own_words_are_counted():
    found = w.measure([row(("buy", "wait"), ("stay in cash", "keep")), row(("buy", "sell"), ("buy", "unclear"))])
    assert found["choices against its own words"] == 0.25 and found["trades against its own words"] == 0.333 and found["words without a decision"] == 0.25 and not found["passed"]
    assert w.measure([row(("buy", "wait"), ("buy", "stay in cash"))])["passed"]
    assert not w.measure([row(("buy", "wait"), ("unclear", "unclear"))])["passed"]  # a judge who never says anything proves nothing
    blocked = w.measure([row(("buy", "wait"), ("buy", "keep")), row(("wait", "wait"), ("buy", "buy"), tries=0)])
    assert blocked["choices against its own words"] == 0 and blocked["not allowed to trade"] == 0.5


def test_the_judge_sees_the_words_but_never_the_choices(monkeypatch):
    seen = []

    async def chat(model, messages, form):
        seen.append((model, messages[1]["content"]))
        return json.dumps(dict(zip(w.settings.symbols, ("buy", "unclear"))))

    monkeypatch.setattr(w, "chat", chat)
    case = {**w.cases()[0], "reason": "Bitcoin: Everything speaks against it and I will wait, so I buy. Ethereum: It rises, so I keep it.", "choices": {"BTCUSDT": "secret", "ETHUSDT": "secret"}}
    assert asyncio.run(w.announced(case)) == {"BTCUSDT": "buy", "ETHUSDT": "unclear"}
    assert seen[0][0] == w.LARGE and "Bitcoin: Everything speaks against it and I will wait. Ethereum: It rises." in seen[0][1] and "secret" not in seen[0][1]


def test_the_judge_can_only_say_what_is_possible():
    owned = w.verdict({"truth": {"bitcoin": "not owned", "ethereum": "loss"}}).model_json_schema()["properties"]
    assert owned["BTCUSDT"]["enum"] == ["buy", "stay in cash", "unclear"] and owned["ETHUSDT"]["enum"] == ["keep", "sell", "unclear"]


def test_a_model_that_thinks_first_gets_the_form_as_text_and_the_others_are_asked_as_always(monkeypatch):
    sent = []

    async def send(model, messages, context, length, think=False, **more):
        sent.append((model, messages, length, think, more))
        return {"thinking": "Let me see {", "content": 'Here it is:\n```json\n{"a": {"b": 1}}\n```'}

    monkeypatch.setattr(big_model.small, "send", send)
    talk = [{"role": "system", "content": "Rules"}, {"role": "user", "content": "Question"}]
    assert asyncio.run(big_model.chat("gpt-oss:20b", talk, {"type": "object"}, 8192, 900)) == '{"a": {"b": 1}}'
    (_, messages, length, think, more) = sent[0]
    assert length == 4900 and think == "medium" and not more and messages[0] == talk[0] and messages[1]["content"].startswith("Question") and '{"type": "object"}' in messages[1]["content"]
    assert talk[1]["content"] == "Question"  # the talk goes on with the plain question
    asyncio.run(big_model.chat("qwen3.5:9b", talk, {"type": "object"}, 8192, 900))
    assert sent[1] == ("qwen3.5:9b", talk, 900, False, {"format": {"type": "object"}})
