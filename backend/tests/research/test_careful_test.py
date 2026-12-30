import asyncio

from app.analyst.model import Choice, Reply
from research import careful_test as c


def test_the_marks(monkeypatch):
    seen = []

    def model(tries):
        async def ask(name, question, truth):
            seen.append(truth)
            wait = Choice(action="wait", percent=0)
            return Reply(reason="x", BTCUSDT=wait, ETHUSDT=wait), tries(len(seen))
        return ask

    monkeypatch.setattr(c, "ask_carefully", model(lambda n: 1))
    good = c.judge(asyncio.run(c.examine("m")))
    assert good["passed"] and good["choices"] == {"buy": 0, "sell": 0, "wait": 96} and seen[0] == {"BTCUSDT": "not owned", "ETHUSDT": "not owned"}
    monkeypatch.setattr(c, "ask_carefully", model(lambda n: 2))
    assert not c.judge(asyncio.run(c.examine("m")))["passed"]  # always needs a correction
    monkeypatch.setattr(c, "ask_carefully", model(lambda n: 0 if n % 10 == 0 else 1))
    assert not c.judge(asyncio.run(c.examine("m")))["passed"]  # locked out in one of ten rounds
