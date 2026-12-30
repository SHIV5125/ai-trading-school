import asyncio
import json
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import numpy as np
import pytest

from app.analyst import forecaster as f
from app.market_data.history import History

START = datetime(2026, 1, 1, tzinfo=timezone.utc)


def prices(*rows) -> History:
    close = np.array(rows, dtype=float)
    return History(np.array([int((START + timedelta(hours=4 * n)).timestamp() * 1000) for n in range(close.shape[1])]), close, close, close, close, close)


def test_it_trades_only_when_the_expected_gain_pays_for_the_trade():
    # A usual week moves 5%, buying and selling costs 0.3%: the chance must be above 53%.
    assert [f.act(c, False, 0.05).action for c in (50, 52, 54, 90)] == ["wait", "wait", "buy", "buy"]
    assert [f.act(c, True, 0.05).action for c in (90, 50, 48, 46)] == ["wait", "wait", "wait", "sell"]
    assert f.act(54, False, 0.01).action == "wait"  # a coin that hardly moves needs a better forecast
    assert f.act(60, False, 0.05).percent == f.SHARE and f.act(60, True, 0.05).percent == 0


def test_usual_week_counts_ups_and_downs():
    up_and_down = [100.0] * 42 + [110.0] * 42 + [99.0] * 42
    assert abs(f.usual_week(prices(up_and_down, [5.0] * 126))["BTCUSDT"] - 0.1) < 1e-9


def test_the_answer_is_asked_again_when_it_cannot_be_read(monkeypatch):
    good = json.dumps({s: {"why": "It fell.", "chance": c} for s, c in (("BTCUSDT", 40), ("ETHUSDT", 65))})
    answers, asked = ["{", good], []

    async def chat(model, talk, form, context, **more):
        asked.append([m["content"] for m in talk])
        return answers.pop(0)
    monkeypatch.setattr(f, "chat", chat)
    problems = []
    reply, tries, chances = asyncio.run(f.ask_chances("m", "question", {"BTCUSDT"}, {"BTCUSDT": 0.05, "ETHUSDT": 0.05}, problems))
    assert (reply.BTCUSDT.action, reply.ETHUSDT.action, tries, chances) == ("sell", "buy", 2, {"BTCUSDT": 40, "ETHUSDT": 65})
    assert "Bitcoin, 40% chance of a rise: It fell." in reply.reason and len(problems) == 1 and len(asked[1]) == 4
    answers[:] = ["{", "{", "{"]
    with pytest.raises(ValueError):
        asyncio.run(f.ask_chances("m", "question", set(), {"BTCUSDT": 0.05, "ETHUSDT": 0.05}, []))


def test_it_is_only_told_about_weeks_that_are_over():
    rising = prices(np.arange(100, 200), np.arange(200, 100, -1))
    said = lambda n, b, e: SimpleNamespace(candle=START + timedelta(hours=4 * n), chances={"BTCUSDT": b, "ETHUSDT": e})
    text = f.describe_forecasts([said(0, 60, 60), said(57, 50, 30), said(58, 90, 90)], rising)
    assert "more than 50, the price was higher a week later in 1 of 2 cases" in text  # the forecast of candle 58 ends after the last known candle
    assert "less than 50, the price was higher a week later in 0 of 1 cases" in text
    assert "none is a week old" in f.describe_forecasts([said(58, 90, 90)], rising)


def test_it_is_never_told_what_it_owns():
    assert "own" not in f.INSTRUCTIONS.replace("known", "").split("Rules:")[1].lower()
