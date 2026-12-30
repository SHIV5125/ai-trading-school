import asyncio
import json
from datetime import timedelta, timezone

import pytest
from pydantic import ValidationError
from sqlalchemy import delete, select
from test_analyst import FEED, FORMING, FOUR_HOURS, NOW, WAIT, candles, shown_to_analysts

from app.analyst import careful, cloud, desk
from app.analyst.news import parse_feed, save_stories
from app.database.tables import LiveCandle, LiveDecision, LiveTrader
from app.live.hire import hire_analysts, hire_careful
from app.market_data.ingest import save

TRUTH = {"BTCUSDT": "loss", "ETHUSDT": "not owned"}


def answer(bitcoin="loss", ethereum="not owned", action="sell", percent=20):
    return json.dumps({"BTCUSDT_now": bitcoin, "ETHUSDT_now": ethereum, "reason": "Because.", "BTCUSDT": {"action": action},
                       "ETHUSDT": {"action": "buy", "percent": percent}})


def model(monkeypatch, *answers):
    talks = []

    async def chat(name, messages, form, context, **_):
        talks.append([dict(m) for m in messages])
        return answers[min(len(talks), len(answers)) - 1]

    monkeypatch.setattr(careful, "chat", chat)
    return talks


def run():
    return asyncio.run(careful.ask_carefully("m", "question", TRUTH))


def test_what_it_owns():
    positions = {"BTCUSDT": {"quantity": 1, "paid_price": 100.0}, "ETHUSDT": {"paid_price": None}}
    assert careful.states(positions, {"BTCUSDT": 99.0, "ETHUSDT": 5.0}) == {"BTCUSDT": "loss", "ETHUSDT": "just bought"}
    assert careful.states({"BTCUSDT": positions["BTCUSDT"]}, {"BTCUSDT": 101.0, "ETHUSDT": 5.0}) == {"BTCUSDT": "gain", "ETHUSDT": "not owned"}


def test_one_that_knows_its_account_may_trade(monkeypatch):
    talks = model(monkeypatch, answer())
    reply, tries = run()
    assert (reply.BTCUSDT.action, reply.ETHUSDT.action, reply.ETHUSDT.percent, tries, len(talks)) == ("sell", "buy", 20, 1, 1)


def test_a_wrong_account_is_corrected_and_asked_again(monkeypatch):
    talks = model(monkeypatch, answer(bitcoin="gain"), answer())
    assert run()[1] == 2
    assert "Bitcoin: you own it and it is below the price you paid." in talks[1][-1]["content"] and "Ethereum" not in talks[1][-1]["content"]


def test_one_that_never_reads_its_account_may_not_trade(monkeypatch):
    for broken in (answer(ethereum="gain"), "no form", answer(percent=90)):
        talks = model(monkeypatch, broken)
        reply, tries = run()
        assert (reply.BTCUSDT.action, reply.ETHUSDT.action, tries, len(talks)) == ("wait", "wait", 0, careful.TRIES)


def test_an_answer_that_was_cut_off_is_asked_for_in_new_words(monkeypatch):
    talks, problems = model(monkeypatch, answer()[:60], answer(bitcoin="gain"), answer()), []
    reply, tries = asyncio.run(careful.ask_carefully("m", "question", TRUTH, problems=problems))
    assert tries == 3 and "shorter sentences" in talks[1][-1]["content"] and talks[1][-2]["content"] == answer()[:60]
    assert problems[0].startswith("unreadable") and "Bitcoin: you own it" in problems[1] and len(problems) == 2


def worded(bitcoin="It fell and the week is weak, so I sell.", ethereum="It is quiet, so I stay in cash.", action="stay in cash", percent=0):
    return json.dumps({"BTCUSDT_now": "loss", "ETHUSDT_now": "not owned", "BTCUSDT": {"why": bitcoin, "action": "sell"}, "ETHUSDT": {"why": ethereum, "action": action, "percent": percent}})


def with_words():
    return asyncio.run(careful.ask_carefully("m", "question", TRUTH, words=True))


def test_one_that_does_what_it_says_may_trade(monkeypatch):
    talks = model(monkeypatch, worded())
    reply, tries = with_words()
    assert (reply.BTCUSDT.action, reply.ETHUSDT.action, tries) == ("sell", "wait", 1) and "Bitcoin: It fell" in reply.reason and "Ethereum: It is quiet" in reply.reason
    assert '"so I stay in cash"' in talks[0][0]["content"] and "at most three short sentences" not in talks[0][0]["content"]


def test_words_and_choices_must_fit(monkeypatch):
    for broken, said in ((worded(action="buy", percent=30), 'you wrote "so I stay in cash" but chose "buy"'), (worded(ethereum="I will wait.", action="buy", percent=30), "does not end with a decision"),
                         (worded(ethereum="Up, so I will buy", action="buy", percent=0), "with 0 percent")):
        talks = model(monkeypatch, broken, worded())
        assert with_words()[1] == 2 and said in talks[1][-1]["content"]
    model(monkeypatch, worded(action="buy", percent=30))
    reply, tries = with_words()
    assert (reply.BTCUSDT.action, tries) == ("wait", 0)
    model(monkeypatch, worded(ethereum="I first thought so I buy, but no, so I stay in cash."))
    assert with_words()[1] == 1  # the last words count


def test_impossible_choices_are_not_offered():
    sheet = careful.form(TRUTH)
    sheet.model_validate_json(answer(action="keep"))
    with pytest.raises(ValidationError):
        sheet.model_validate_json(answer(action="buy"))  # it owns that one
    choices = sheet.model_json_schema()["$defs"]
    assert choices["OwnedBTCUSDT"]["properties"]["action"]["enum"] == ["keep", "sell"] and choices["NewETHUSDT"]["properties"]["action"]["enum"] == ["buy", "stay in cash"]
    assert list(sheet.model_fields)[:3] == ["BTCUSDT_now", "ETHUSDT_now", "reason"]  # first what it owns, then the reason


def hired(database, **skills):
    for symbol in ("BTCUSDT", "ETHUSDT"):
        save(candles(symbol))
    save_stories(parse_feed("A", FEED, NOW))
    hire_analysts("test-model")
    hire_careful("big-model", **(skills or {"news": True}))
    with database.begin() as db:
        db.add(LiveDecision(trader_id=3, candle=FORMING - timedelta(days=2), choices={"BTCUSDT": WAIT, "ETHUSDT": WAIT}, reason="From a headline.", story_ids=[], prompt="p"))
        db.add(LiveCandle(trader_id=3, candle=FORMING - FOUR_HOURS, equity=9000.0, cash=9000.0, positions={}, orders={"BTCUSDT": 0.4}))


def test_it_decides_with_the_others_and_leaves_their_question_alone(empty_database, monkeypatch):
    hired(empty_database)
    asked = []

    async def ask(name, question, truth, rules, words):
        assert "once every 4 hours" in rules and not words
        asked.append((name, question, truth))
        return careful.Reply(reason="Fine.", BTCUSDT=WAIT, ETHUSDT=WAIT), 2

    monkeypatch.setattr(desk, "ask_carefully", ask)
    monkeypatch.setattr(desk, "CAREFUL_ENDS", timedelta(0))
    others = asyncio.run(shown_to_analysts(monkeypatch))
    (name, question, truth), = asked
    assert len(others) == 2 and not any("past choices" in o for o in others)
    assert name == "big-model" and truth == {"BTCUSDT": "just bought", "ETHUSDT": "not owned"}
    assert "You hold Bitcoin, bought in the last 4 hours." in question and "News" in question
    assert "Your past choices" in question and "From a headline." not in question  # GitHub cannot read its old reasons
    with empty_database() as db:
        assert db.scalar(select(LiveDecision.prompt).filter_by(trader_id=3, candle=FORMING)).endswith("(Read its account correctly at try 2.)")


def test_once_a_day_means_the_close_at_midnight_or_the_first_round_after_it(empty_database):
    hired(empty_database, daily=True)
    with empty_database.begin() as db:
        db.get(LiveTrader, 3).first_candle = FORMING - timedelta(days=9)
    midnight = desk.midnight_round(FORMING)
    assert (midnight + FOUR_HOURS).astimezone(timezone.utc).hour == 0 and midnight <= FORMING < midnight + timedelta(days=1)
    waits = lambda candle: 3 in [t.id for t in desk.undecided(candle)]
    assert waits(midnight) and waits(midnight + FOUR_HOURS)  # the last choice is older than a day
    with empty_database.begin() as db:
        db.add(LiveDecision(trader_id=3, candle=midnight + FOUR_HOURS, choices={"BTCUSDT": WAIT, "ETHUSDT": WAIT}, reason="", story_ids=[], prompt=""))
    assert not waits(midnight + FOUR_HOURS) and not waits(midnight + 5 * FOUR_HOURS) and waits(midnight + 6 * FOUR_HOURS)


def test_once_a_week_means_seven_days_after_the_last_decision(empty_database):
    hired(empty_database, weekly=True)
    with empty_database.begin() as db:
        db.get(LiveTrader, 3).first_candle = FORMING - timedelta(days=20)
    midnight, day = desk.midnight_round(FORMING), timedelta(days=1)
    waits = lambda candle: 3 in [t.id for t in desk.undecided(candle)]
    for last in (midnight, midnight + FOUR_HOURS):  # on time, or one round late because the first was missed
        with empty_database.begin() as db:
            db.execute(delete(LiveDecision).filter_by(trader_id=3))
            db.add(LiveDecision(trader_id=3, candle=last, choices={"BTCUSDT": WAIT, "ETHUSDT": WAIT}, reason="", story_ids=[], prompt=""))
        assert not any(waits(midnight + n * day) for n in range(7) if midnight + n * day >= last) and not waits(midnight + 7 * day - FOUR_HOURS) and waits(midnight + 7 * day)


def test_the_skills_from_school_arrive_in_the_live_question(empty_database, monkeypatch):
    hired(empty_database, daily=True, experience=True, words=True, thinks=True, mirror=True)
    asked = []

    async def ask(name, question, truth, rules, words, think):
        assert think
        asked.append((question, rules, words))
        return careful.Reply(reason="Fine.", BTCUSDT=WAIT, ETHUSDT=WAIT), 1

    monkeypatch.setattr(desk, "ask_carefully", ask)
    monkeypatch.setattr(desk, "CAREFUL_ENDS", timedelta(0))
    others = asyncio.run(shown_to_analysts(monkeypatch))
    (question, rules, words), = asked
    assert words and "once a day" in rules and "situations like this" in question and "News" not in question and "Your habits" in question
    assert not any("situations like this" in o for o in others)


@pytest.mark.parametrize("weekly", [True, False])
def test_a_blocked_weekly_one_is_asked_again(empty_database, monkeypatch, weekly):
    hired(empty_database, daily=True, weekly=weekly)
    with empty_database.begin() as db:
        db.execute(delete(LiveDecision).filter_by(trader_id=3))
    asked = []

    async def blocked(*_, **__):
        asked.append(1)
        return careful.Reply(reason="Blocked.", BTCUSDT=WAIT, ETHUSDT=WAIT), 0

    monkeypatch.setattr(desk, "ask_carefully", blocked)
    monkeypatch.setattr(desk, "CAREFUL_ENDS", timedelta(0))
    asyncio.run(shown_to_analysts(monkeypatch))
    with empty_database() as db:
        assert asked == [1] and (db.scalar(select(LiveDecision).filter_by(trader_id=3)) is None) == weekly
    assert (3 in [t.id for t in desk.undecided(FORMING)]) == weekly


def test_a_slow_one_does_not_make_the_others_late(empty_database, monkeypatch):
    hired(empty_database)

    async def never(*_):
        await asyncio.sleep(60)

    async def nothing(*_):
        return 0

    monkeypatch.setattr(desk, "ask_carefully", never)
    monkeypatch.setattr(desk, "CAREFUL_ENDS", FOUR_HOURS)  # its time is over at once
    monkeypatch.setattr(cloud, "ingest", nothing)
    monkeypatch.setattr(cloud, "update_all", lambda: None)
    real = asyncio.sleep
    monkeypatch.setattr(cloud.asyncio, "sleep", lambda seconds: real(0) if seconds == 10 else real(seconds))

    async def round_():
        undecided = desk.undecided
        monkeypatch.setattr(desk, "undecided", lambda candle: [])
        await shown_to_analysts(monkeypatch)  # nobody decides yet: this only sets the prices and the answers of the others
        monkeypatch.setattr(desk, "undecided", undecided)
        await asyncio.wait_for(cloud.let_them_decide(FORMING, NOW + 2 * FOUR_HOURS), 30)

    asyncio.run(round_())
    with empty_database() as db:
        assert db.scalars(select(LiveDecision.trader_id).filter_by(candle=FORMING).order_by(LiveDecision.trader_id)).all() == [1, 2]


def test_its_reasons_stay_locked(empty_database):
    hired(empty_database)
    assert "reason" not in cloud.pack(FORMING - timedelta(days=2))["traders"]["3"]
