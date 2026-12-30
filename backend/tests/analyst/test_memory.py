import asyncio
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import numpy as np
import pytest
from test_analyst import FORMING, FOUR_HOURS, candles, shown_to_analysts

from app.analyst.memory import AHEAD, LATEST, WEEK, describe_habits, describe_memory, meaning, outcomes, was_right, what_it_did
from app.database.tables import LiveDecision
from app.live.hire import hire_analysts, hire_learner
from app.market_data.history import History
from app.market_data.ingest import save

START = datetime(2026, 1, 1, tzinfo=timezone.utc)


def history(count):
    time = np.array([int((START + n * FOUR_HOURS).timestamp() * 1000) for n in range(count)])
    opens = np.stack([100.0 + np.arange(count), 2000.0 - np.arange(count)])  # Bitcoin always rises, Ethereum always falls
    return History(time, opens, opens, opens, opens, opens)


def decision(n, bitcoin="buy", ethereum="wait", reason="Because."):
    return SimpleNamespace(candle=START + n * FOUR_HOURS, reason=reason,
                           choices={"BTCUSDT": {"action": bitcoin, "percent": 10}, "ETHUSDT": {"action": ethereum, "percent": 0}})


def test_only_finished_days_are_judged_from_the_next_open():
    past = [decision(0), decision(3), decision(4)]
    known = outcomes(past, history(10))  # candle 9 is the last finished one, so only choices up to candle 3 are over
    assert [d.candle for d, _ in known] == [past[0].candle, past[1].candle]
    assert known[0][1]["BTCUSDT"] == pytest.approx(106 / 101 - 1) and known[0][1]["ETHUSDT"] == pytest.approx(1994 / 1999 - 1)


def test_future_prices_cannot_change_what_it_is_told():
    past, short, long = [decision(n) for n in range(12)], history(12), history(30)
    until_now = History(*(a[..., :12] for a in long))
    assert describe_memory(past, {}, short) == describe_memory(past, {}, until_now)
    assert len(outcomes(past, short)) == 12 - AHEAD


def test_the_record_is_counted_and_stays_short():
    past = [decision(n, "buy" if n % 2 else "wait", reason="word " * 200) for n in range(500)]
    text = describe_memory(past, {}, history(510))
    assert "Bitcoin, stayed in cash: right 0 of 250 times" in text and "Ethereum, stayed in cash: right 500 of 500 times" in text
    assert text.count("Your reason:") == LATEST and len(text) < 3000


def test_a_new_learner_has_no_record():
    assert "None has a known result" in describe_memory([], {}, history(10))


def test_learner_sees_the_plain_question_plus_its_own_record(empty_database, monkeypatch):
    for symbol in ("BTCUSDT", "ETHUSDT"):
        save(candles(symbol))
    hire_analysts("test-model")
    hire_learner("test-model")
    wait = {"action": "wait", "percent": 0}
    with empty_database.begin() as db:
        for trader_id, reason in ((2, "Not mine."), (3, "My old idea.")):
            db.add(LiveDecision(trader_id=trader_id, candle=FORMING - timedelta(days=2), choices={"BTCUSDT": wait, "ETHUSDT": wait}, reason=reason, story_ids=[], prompt="p"))
    _, plain, learner = asyncio.run(shown_to_analysts(monkeypatch))
    assert learner.startswith(plain) and "past choices" not in plain
    assert "My old idea." in learner and "Not mine." not in learner

def test_waiting_is_judged_by_what_it_owned():
    assert [what_it_did(a, held) for held in (False, True) for a in ("buy", "sell", "wait")] == ["bought", "stayed in cash", "stayed in cash", "kept", "sold", "kept"]
    assert meaning("stayed in cash", 0.03) == "wrong, missed a rise" and meaning("stayed in cash", -0.03) == "right, avoided a fall"
    assert not was_right("bought", 0.002) and was_right("kept", 0.002)  # 0.2% does not pay for buying and selling
    owned = {(START + n * FOUR_HOURS): {"BTCUSDT"} for n in range(3)}
    text = describe_memory([decision(n, "wait") for n in range(3)], owned, history(20))
    assert "Bitcoin, kept: right 3 of 3" in text and "Ethereum, stayed in cash: right 3 of 3" in text


def test_a_week_is_judged_at_its_end():
    """Asked again 42 candles later, it already knows how the last week ended, and no price after that is used."""
    past = [decision(0, "buy")]
    assert "None has a known result" in describe_memory(past, {}, history(WEEK), weekly=True)
    (_, move), = outcomes(past, history(42), WEEK)
    known = history(42)
    assert move["BTCUSDT"] == known.close[0, 41] / known.open[0, 1] - 1 and "end of its week" in describe_memory(past, {}, known, weekly=True)
    assert "24 hours later" in describe_memory(past, {}, known)


def test_the_mirror_counts_its_own_habits():
    def fill(day, quantity, price, symbol="BTCUSDT"):
        value = quantity * price
        return SimpleNamespace(symbol=symbol, candle=START + timedelta(days=day), quantity=quantity, price=price, cash_change=-value * 1.0015 if quantity > 0 else -value * 0.9985)

    now = START + timedelta(days=20)
    assert "not traded yet" in describe_habits([], now)
    text = describe_habits([fill(0, 10, 100), fill(1, 5, 50, "ETHUSDT"), fill(2, -10, 98), fill(3, 10, 99), fill(9, -10, 120), fill(15, 10, 110)], now)
    assert "- 6 purchases and sales in 20 days. They cost you $" + f"{(1000 + 250 + 980 + 990 + 1200 + 1100) * 0.0015:.0f}." in text
    assert "1 of 2 finished trades lost money, after 2 days" in text and "1 of 2 finished trades earned money, after 6 days" in text
    assert "- 1 time you bought a coin back within 2 days after selling it, at a price 1.0% higher" in text  # not the one six days later
