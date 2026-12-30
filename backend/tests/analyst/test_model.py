import asyncio
import json
from copy import deepcopy

import pytest

from app.analyst import careful, forecaster, model

TRUTH = {"BTCUSDT": "not owned", "ETHUSDT": "not owned"}


def fake_ollama(monkeypatch, *messages, words_in_question=1000):
    """Answers like Ollama. Returns everything it was sent."""
    sent = []

    class Reply:
        def __init__(self, message):
            self.message = message

        def raise_for_status(self):
            pass

        def json(self):
            return {"message": self.message, "prompt_eval_count": words_in_question}

    async def post(self, url, json):
        sent.append(deepcopy(json))  # the talk goes on in the same list
        return Reply(messages[min(len(sent), len(messages)) - 1])

    monkeypatch.setattr(model.httpx.AsyncClient, "post", post)
    return sent


def test_thoughts_can_never_use_up_the_room_for_the_form(monkeypatch):
    good = json.dumps({"BTCUSDT_now": "not owned", "ETHUSDT_now": "not owned", "reason": "Calm.", "BTCUSDT": {"action": "stay in cash", "percent": 0}, "ETHUSDT": {"action": "buy", "percent": 20}})
    sent = fake_ollama(monkeypatch, {"thinking": "Bitcoin falls, so", "content": ""}, {"content": "{cut off"}, {"content": good})  # the thoughts were stopped in the middle
    reply, tries = asyncio.run(careful.ask_carefully("m", "question", TRUTH, think=True))
    assert tries == 2 and reply.ETHUSDT.action == "buy" and reply.BTCUSDT.action == "wait"
    assert [m["think"] for m in sent] == [True, False, False]  # it thinks once, also when the form has to be filled in again
    assert ["format" in m for m in sent] == [False, True, True]
    assert sent[0]["options"]["num_predict"] == model.THOUGHTS and sent[1]["options"]["num_predict"] == model.ANSWER
    assert [m["content"] for m in sent[1]["messages"][-2:]] == ["Bitcoin falls, so", model.TIME_IS_UP]


def test_the_forecaster_can_think_too(monkeypatch):
    sent = fake_ollama(monkeypatch, {"thinking": "Up.", "content": "Yes, up."}, {"content": "{"})
    with pytest.raises(ValueError):
        asyncio.run(forecaster.ask_chances("m", "question", set(), {"BTCUSDT": 0.05, "ETHUSDT": 0.05}, [], think=True))
    assert [m["think"] for m in sent] == [True] + [False] * forecaster.TRIES and sent[1]["messages"][-2]["content"] == "Up.\nYes, up."


def test_no_thoughts_or_too_little_room_is_a_missed_round_and_not_a_decision(monkeypatch):
    fake_ollama(monkeypatch, {"thinking": "", "content": " "})
    with pytest.raises(ValueError, match="did not think"):
        asyncio.run(careful.ask_carefully("m", "question", TRUTH, think=True))
    fake_ollama(monkeypatch, {"content": "{}"}, words_in_question=careful.CONTEXT)
    with pytest.raises(ValueError, match="too long"):
        asyncio.run(careful.ask_carefully("m", "question", TRUTH))


def test_without_thinking_nothing_changed(monkeypatch):
    sent = fake_ollama(monkeypatch, {"content": "{}"})
    assert asyncio.run(model.chat("m", [{"role": "user", "content": "q"}], {"type": "object"})) == "{}"
    assert sent == [{"model": "m", "stream": False, "think": False, "format": {"type": "object"}, "messages": [{"role": "user", "content": "q"}],
                     "options": {"temperature": 0, "seed": 1, "num_ctx": 4096, "num_predict": 400}, "keep_alive": "2m"}]
