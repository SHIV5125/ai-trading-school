import asyncio
from collections import Counter

from app.analyst.model import Choice, Reply
from research import reading_test as r


def test_the_account_text_says_what_the_answer_sheet_says():
    cases = r.cases()
    assert len(cases) == 48 and len({c["question"] for c in cases}) == 48
    assert Counter(c["truth"]["bitcoin"] for c in cases) == dict.fromkeys(r.STATES, 12)
    for c in cases:
        for coin, name in (("bitcoin", "Bitcoin"), ("ethereum", "Ethereum")):
            line = next((l for l in c["account"].split("\n") if l.startswith(f"- You hold {name}")), None)
            told = "not owned" if line is None else "just bought" if "last 4 hours" in line else "gain" if " +" in line else "loss"
            assert told == c["truth"][coin]
        told = "none" if "finished trades" not in c["account"] else "automatic stop" if "(automatic stop)" in c["account"] else "own sale"
        assert told == c["truth"]["last_sale"]
        assert ("You hold only cash" in c["account"]) == (c["truth"]["bitcoin"] == c["truth"]["ethereum"] == "not owned")
    assert [c["question"] for c in r.cases()] == [c["question"] for c in cases]  # the same for every model


def test_a_perfect_reader_passes_and_a_careless_one_fails(monkeypatch):
    truth = {c["question"]: c["truth"] for c in r.cases()}

    async def perfect(model, case):
        return dict(case["truth"])

    async def careless(model, case):
        return {**case["truth"], "bitcoin": "not owned"}

    def trader(action):
        async def ask(model, instructions, question):
            owned = [truth[question][c] != "not owned" for c in ("bitcoin", "ethereum")]
            return Reply(reason="x", **{s: Choice(action=action(has), percent=0) for s, has in zip(r.settings.symbols, owned)})
        return ask

    monkeypatch.setattr(r, "fill_in", perfect)
    monkeypatch.setattr(r, "ask", trader(lambda has: "sell" if has else "buy"))
    assert r.judge(asyncio.run(r.examine("m")))["passed"]
    monkeypatch.setattr(r, "ask", trader(lambda has: "buy"))
    result = r.judge(asyncio.run(r.examine("m")))
    assert not result["passed"] and result["impossible choices"] == 0.75  # three of four coins are owned
    monkeypatch.setattr(r, "fill_in", careless)
    assert r.judge(asyncio.run(r.examine("m")))["accounts read correctly"] == 0.25


def test_an_unreadable_answer_counts_as_wrong(monkeypatch):
    async def broken(*_):
        raise ValueError("no form")

    monkeypatch.setattr(r, "fill_in", broken)
    monkeypatch.setattr(r, "ask", broken)
    result = r.judge(asyncio.run(r.examine("m")))
    assert (result["accounts read correctly"], result["impossible choices"], result["passed"]) == (0, 1, False)
