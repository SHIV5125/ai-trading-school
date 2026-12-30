import asyncio
import json
import sys
from itertools import product
from datetime import datetime, timedelta, timezone
from pathlib import Path

import numpy as np
import pytest
from sqlalchemy import text

sys.path.append(str(Path(__file__).parents[1] / "analyst"))
from test_analyst import FORMING, FOUR_HOURS, candles, shown_to_analysts  # noqa: E402

from app.analyst.model import Reply  # noqa: E402
from app.database.tables import LiveDecision, LiveTrader  # noqa: E402
from app.live.paper_trader import moment, update_all  # noqa: E402
from app.market_data.history import History, load_history  # noqa: E402
from app.market_data.ingest import save  # noqa: E402
from research import ai_school as s  # noqa: E402

WAIT = {"action": "wait", "percent": 0}
PLAN = [("buy", "wait"), ("wait", "buy"), ("sell", "wait"), ("buy", "wait"), ("wait", "sell")]


def prices(count=260, seed=1):
    luck = np.random.default_rng(seed)
    close = np.array([[50_000.0], [1_600.0]]) * np.exp(luck.normal(0, 0.012, (2, count)).cumsum(axis=1))
    opened = np.concatenate([close[:, :1], close[:, :-1]], axis=1)
    time = np.arange(count) * 14_400_000 + 1_775_000_000_000 // 14_400_000 * 14_400_000
    return History(time, opened, np.maximum(opened, close) * 1.004, np.minimum(opened, close) * 0.996, close, np.ones((2, count)))


def planned(questions):
    async def ask(model, instructions, question):
        bitcoin, ethereum = PLAN[len(questions) % len(PLAN)]
        questions.append(question)
        one = lambda action: {"action": action, "percent": 30 if action == "buy" else 0}
        return Reply(reason=f"Reason {len(questions)}.", BTCUSDT=one(bitcoin), ETHUSDT=one(ethereum))
    return ask


def test_the_question_is_word_for_word_the_live_one(empty_database, monkeypatch):
    """The same decisions, once through the school and once through the database and the live programs."""
    for symbol in ("BTCUSDT", "ETHUSDT"):
        save(candles(symbol))
    past = load_history()
    begin = len(past.time) - 13
    now = np.array([[110.0], [90.0]])
    whole = History(np.append(past.time, past.time[-1] + 14_400_000), *(np.concatenate([c, now], axis=1) for c in past[1:]))
    for kind in ({"model": "m"}, {"model": "m", "learns": True}):
        asked = []
        monkeypatch.setattr(s, "ask", planned(asked))
        done = asyncio.run(s.live(kind, whole, begin))
        with empty_database.begin() as db:
            db.query(LiveDecision).delete()
            for table in ("live_fills", "live_candles", "live_traders"):
                db.execute(text(f"delete from {table}"))
            db.add(LiveTrader(id=1, name="ai", analyst={"reads_news": False, **kind}, first_candle=moment(whole.time[begin])))
            db.flush()
            for n in done["rounds"][:-1]:
                db.add(LiveDecision(trader_id=1, candle=datetime.fromisoformat(n["candle"]), choices=n["choices"], reason=n["reason"], story_ids=[], prompt=""))
        update_all()
        (live_question,) = asyncio.run(shown_to_analysts(monkeypatch))
        assert live_question == asked[-1] and len(asked) == 14
        assert ("Your past choices" in live_question) == bool(kind.get("learns")) and "Your latest finished trades" in live_question


@pytest.mark.parametrize("kind", [{"model": "m"}, {"model": "m", "learns": True}, {"model": "m", "careful": True}, {"model": "m", "careful": True, "daily": True, "experience": True}])
def test_later_prices_change_no_question_and_no_trade(monkeypatch, kind):
    first, second = prices(), prices()
    for column in second[1:]:
        column[:, 240:] *= 1.5
    seen = []
    for history in (first, second):
        asked = []
        ask = planned(asked)

        async def careful(model, question, truth, instructions, words, problems):
            assert ("once a day" in instructions) == bool(kind.get("daily"))
            return await ask(model, "", question), 1

        monkeypatch.setattr(s, "ask", ask)
        monkeypatch.setattr(s, "ask_carefully", careful)
        seen.append((asked, asyncio.run(s.live(kind, history, 210))))
    (a, one), (b, two) = seen
    same = 30 if len(a) == 50 else sum(s.datetime.fromisoformat(n["candle"]) < moment(prices().time[240]) for n in one["rounds"])
    assert a[:same] == b[:same] and a[same] != b[same]  # rounds 210 to 239
    assert len(a) == 50 or (len(a) in (8, 9) and all("situations like this" in q for q in a))  # once a day
    assert one["equity"][:30] == two["equity"][:30] and one["rounds"] != [] and len(one["equity"]) == 50


def test_missed_rounds_and_measures(monkeypatch):
    async def broken(*_):
        raise ValueError("no answer")

    monkeypatch.setattr(s, "ask", broken)
    idle = asyncio.run(s.live({"model": "m"}, prices(), 210))
    assert s.measure({(0, 0): idle})["missed"] == 50 and s.measure({(0, 0): idle})["result"] == 0
    monkeypatch.setattr(s, "ask", planned([]))
    busy = asyncio.run(s.live({"model": "m"}, prices(), 210))
    m, twice = s.measure({(0, 0): busy, (1, 0): busy}), s.measure({(0, 0): busy, (0, 1): busy})
    assert twice["days"] == 8 and m["days"] == 17 and twice["trades a month"] == m["trades a month"]  # another pair adds an account, but no days
    assert m["trades a month"] > 30 and m["costs a year"] > 0.3 and m["impossible choices"] > 0  # the plan sometimes buys what it owns
    assert m["result"] == pytest.approx((busy["equity"][-1] / 10_000) ** 2 - 1, abs=1e-4)


def test_a_stopped_account_continues_as_if_nothing_had_happened(monkeypatch):
    kind = {"model": "m", "learns": True}
    asked = []
    monkeypatch.setattr(s, "ask", planned(asked))
    whole = asyncio.run(s.live(kind, prices(), 210))
    first = asked[:]
    asked.clear()
    half = {"rounds": whole["rounds"][:20]}
    asked += first[:20]  # so that the plan goes on where it stopped
    again = asyncio.run(s.live(kind, prices(), 210, half["rounds"]))
    assert asked == first and again["equity"] == whole["equity"] and again["fills"] == whole["fills"]
    assert asyncio.run(s.live(kind, prices(), 210, half["rounds"], until=0)) == half  # out of time: the rounds so far


def test_a_better_trader_is_seen_although_the_market_is_wild():
    luck = np.random.default_rng(3)
    market = luck.normal(0, 0.012, 860)
    part = lambda extra: {"equity": (10_000 * np.cumprod(1 + 0.5 * market + extra + luck.normal(0, 0.001, 860))).tolist(), "market": market.tolist()}
    one = lambda extra: {(0, 0): part(extra)}
    assert s.compare(one(0.0003), one(0))["clearly better"] and not s.compare(one(0), one(0))["clearly better"]


def test_the_report_reads_the_files(tmp_path, monkeypatch):
    monkeypatch.setattr(s, "ask", planned([]))
    done = asyncio.run(s.live({"model": "m"}, prices(), 210))
    for name in ("small-0-0", "small-0-1", "careful-small-0-1", "notes"):
        (tmp_path / f"{name}.json").write_text(s.json.dumps(done))
    result = s.report(tmp_path)
    assert result["accounts"] == 24 and result["lines"]["small"][0] == [int(s.FIRST.timestamp() * 1000), 10_000] and len(result["lines"]["holding"]) == 1 + 50 // 6
    assert result["lines"]["small"][-1][1] == pytest.approx(done["equity"][47], abs=1) and result["traders"]["small"]["accounts"] == 2 and result["traders"]["careful-small"]["accounts"] == 1
    assert result["compared"] == {"careful-small against small": {"accounts": 1, "a year": 0.0, "t": 0.0, "clearly better": False}}


def test_the_exam_days_are_closed():
    assert s.FIRST + 12 * s.ROUNDS * s.STEP == s.datetime(2026, 12, 28, tzinfo=s.timezone.utc) and not set(s.PRACTICE) & set(s.EXAM)
    assert timedelta(days=24) == s.ROUNDS * s.STEP and FOUR_HOURS == s.STEP and FORMING


def test_the_marks_of_the_exam():
    him = {"accounts": 24, "rounds": 96, "impossible choices": 0, "missed": 1, "blocked": 4, "result": 0.03}
    found = {"accounts": 24, "traders": {"weekly": him, "small": {"accounts": 24}, "rule": {"accounts": 24, "result": 0.01}}, "compared": {"weekly against small": {"t": 2.1}}}
    assert all(s.judge(found, "weekly").values())
    for worse in ({"missed": 2}, {"blocked": 5}, {"impossible choices": 2}, {"result": 0.005}, {"result": -0.01}):
        assert not all(s.judge({**found, "traders": {**found["traders"], "weekly": {**him, **worse}}}, "weekly").values())
    assert not all(s.judge({**found, "compared": {"weekly against small": {"t": 1.9}}}, "weekly").values())
    with pytest.raises(SystemExit, match="nothing is judged"):
        s.judge({**found, "traders": {**found["traders"], "small": {"accounts": 23}}}, "weekly")


def test_the_film_has_real_coins_and_no_news(tmp_path, monkeypatch):
    async def careful(*_, **__):
        return await planned([])(*("m", "", "")), 1

    monkeypatch.setattr(s, "ask_carefully", careful)
    done = asyncio.run(s.live({"model": "m", "careful": True, "daily": True}, prices(), 210))
    for name in ("daily-0-0", "daily-1-0", "daily-2-1", "all-skills-news-0-0", "small-0-0"):
        (tmp_path / f"{name}.json").write_text(s.json.dumps(done))
    watch = s.report(tmp_path)["watch"]
    assert list(watch) == ["daily"] and watch["daily"]["begins"] == int((s.FIRST + s.ROUNDS * s.STEP).timestamp() * 1000)
    assert len(watch["daily"]["equity"]) == 50 and watch["daily"]["trades"][0][2] == "buy" and watch["daily"]["thoughts"]


def test_headlines_are_those_of_the_day_and_never_later(monkeypatch, tmp_path):
    monkeypatch.setattr(s.past_news, "FOLDER", tmp_path)
    story = lambda title, at: {"link": f"https://x/{title}", "source": "A", "title": title, "summary": "", "published_at": f"2026-03-{at}:00+00:00"}
    (tmp_path / "2026-03-15.json").write_text(s.json.dumps({"stories": [story("Evening", "15T22:45"), story("Later", "15T23:50"), story("Morning", "15T08:45"), story("Old", "14T20:00")]}))
    day = s.datetime(2026, 3, 15, tzinfo=s.timezone.utc)
    assert s.headlines(day) == "News\n- 1h ago, A: Evening\n- 15h ago, A: Morning"
    history = prices()
    history = History(history.time - history.time[215] + int((day + timedelta(hours=20)).timestamp() * 1000), *history[1:])
    text, _ = s.question({"news": True}, history, 215, None, [], [], {})
    assert text.endswith("Morning") and "Your account" in text


def test_a_silent_model_stops_the_account_and_is_no_missed_round(monkeypatch):
    calls = []

    async def dead(*_):
        calls.append(1)
        raise s.httpx.ConnectError("refused")

    async def at_once(_):
        pass

    monkeypatch.setattr(s, "ask", dead)
    monkeypatch.setattr(s.asyncio, "sleep", at_once)
    assert asyncio.run(s.live({"model": "m"}, prices(), 210)) == {"rounds": []} and len(calls) == 3


@pytest.mark.parametrize("name", ["weekly", "thinks"])
def test_the_patient_one_decides_on_the_first_midnight_and_every_seventh_after_it(monkeypatch, name):
    rules = []

    async def carefully(model, text, truth, instructions, words, problems, think=False):
        assert words and think == (name == "thinks")
        rules.append(instructions)
        return await planned([])("m", "", ""), 1

    monkeypatch.setattr(s, "ask_carefully", carefully)
    done = asyncio.run(s.live(s.VARIANTS[name], prices(), 210))
    at = [s.datetime.fromisoformat(n["candle"]) for n in done["rounds"]]
    assert len(at) == 2 and at[1] - at[0] == timedelta(days=7) and at[0].hour == s.MIDNIGHT and "only once a week" in rules[0]


def test_a_blocked_patient_one_is_asked_again_and_does_not_sit_still_for_a_week(monkeypatch):
    answers = iter([1, 0, 0, 1, 1])  # tries: 0 is blocked

    async def carefully(*_, **__):
        return await planned([])("m", "", ""), next(answers)

    monkeypatch.setattr(s, "ask_carefully", carefully)
    done = asyncio.run(s.live(s.VARIANTS["weekly"], prices(320), 210))
    at = [s.datetime.fromisoformat(n["candle"]) for n in done["rounds"]]
    assert [b - a for a, b in zip(at, at[1:])] == [timedelta(days=7), timedelta(hours=4), timedelta(hours=4), timedelta(days=6, hours=16)] and at[4].hour == s.MIDNIGHT


def test_a_blocked_round_is_no_choice_of_its_own(monkeypatch):
    """It was made to wait. Told that this was "right", it would learn from something it never did."""
    asked = []

    def carefully(blocked):
        async def answer(_, text, *__, **___):
            asked[-1].append(text)
            wait = {"action": "wait", "percent": 0}
            return Reply(reason="Because.", BTCUSDT=wait, ETHUSDT=wait), 0 if blocked and len(asked[-1]) == 3 else 1
        return answer

    for blocked in (False, True):
        asked.append([])
        monkeypatch.setattr(s, "ask_carefully", carefully(blocked))
        asyncio.run(s.live({"model": "m", "careful": True}, prices(230), 210))
    count = [int(texts[-1].split("Bitcoin, stayed in cash: right ")[1].split(" of ")[1].split(" ")[0]) for texts in asked]
    assert len(asked[0]) == len(asked[1]) and count[0] - count[1] == 1


def test_what_becomes_public(monkeypatch, tmp_path):
    """No words of a trader that read news, and no account in which the model hardly ever answered."""
    async def load(*_):
        return prices(), 210

    def run(name, choices, tries=1):
        async def lived(*_):
            return {"equity": [10_000.0], "market": [0.0], "fills": [], "rounds": [{"candle": "", "owned": [], "choices": c, "reason": "A headline", "tries": tries, "seconds": 1.0} for c in choices]}
        monkeypatch.setattr(s, "live", lived)
        monkeypatch.setattr(s.sys, "argv", ["x", "live", name, "0", "0", str(tmp_path)])
        asyncio.run(s.main())
        return s.json.loads((tmp_path / f"{name}-0-0.json").read_text())["rounds"][0]["reason"]

    monkeypatch.setattr(s, "load", load)
    wait = {c: {"action": "wait", "percent": 0} for c in s.settings.symbols}
    assert run("all-skills-news", [wait] * 24) == "" and run("all-skills", [wait] * 24) == "A headline"
    with pytest.raises(SystemExit, match="2 of 24 rounds missed"):
        run("daily", [wait] * 22 + [None] * 2)
    with pytest.raises(SystemExit, match="24 of 24 answers could not be used"):
        run("thinks", [wait] * 24, tries=0)  # it looked like 24 quiet days on 30 December


def test_the_one_trader_is_chosen_by_the_written_rule():
    def found(**t):
        names = ("weekly", "all-skills", "words-large", "experienced-large", "mirror", "thinks")
        pairs = {"weekly against all-skills": 0, "all-skills against words-large": 0, "mirror against all-skills": 0, "thinks against weekly": 0}
        return {"accounts": 24, "traders": {n: {"accounts": 24} for n in names}, "compared": {k: {"t": t.get(k.split(" ")[0].replace("-", "_") + "_" + k.split(" ")[2].replace("-", "_"), v)} for k, v in pairs.items()}}

    weekly = {"careful", "daily", "weekly", "words", "experience"}
    assert s.choose(found(), True) == weekly
    assert s.choose(found(weekly_all_skills=-1.9, mirror_all_skills=1.9), True) == weekly  # not clear enough
    assert s.choose(found(weekly_all_skills=-2.1), True) == weekly - {"weekly"}
    assert s.choose(found(all_skills_words_large=-2.1), True) == weekly - {"experience"}
    assert s.choose(found(mirror_all_skills=2.1, thinks_weekly=2.1), True) == weekly | {"mirror", "thinks"}
    half = found()
    half["traders"]["mirror"]["accounts"] = 23
    faulty = found()
    faulty["traders"]["mirror"] |= {"rounds": 100, "blocked": 6}
    for wrong, says, why in ((half, True, "not lived all"), (faulty, True, "blocked"), (found(), False, "nobody goes")):
        with pytest.raises(SystemExit, match=why):
            s.choose(wrong, says)


def test_whatever_the_rule_chooses_can_go_to_the_exam_and_be_judged(tmp_path):
    """On 30 December most mixes of skills had no version, so the exam could have stopped on its first evening."""
    names = ("weekly", "all-skills", "words-large", "mirror", "thinks", "forecaster")
    pairs = ("weekly against all-skills", "all-skills against words-large", "mirror against all-skills", "thinks against weekly", "forecaster against weekly")
    chosen = set()
    for t in product((-3, 0, 3), repeat=len(pairs)):
        skills = s.choose({"accounts": 24, "traders": {n: {"accounts": 24} for n in names}, "compared": {p: {"t": v} for p, v in zip(pairs, t)}}, True)
        chosen.add(s.version(skills))
        assert {k for k in s.VARIANTS[s.version(skills)] if k != "model"} == skills and s.VARIANTS[s.version(skills)]["model"] == s.LARGE
    assert len(chosen) == 17 and {"weekly", "all-skills", "mirror", "thinks", "forecaster", "words-large", "chosen-weekly"} <= chosen

    account = asyncio.run(s.live(s.VARIANTS["rule"], prices(), 210))
    for place in (f"{part}-{pair}" for part in s.EXAM for pair in range(len(s.PAIRS))):
        for name in ("small", "rule"):
            (tmp_path / f"{name}-{place}.json").write_text(s.json.dumps(account))
    for name in chosen:
        for file in tmp_path.glob("rule-*.json"):
            (tmp_path / file.name.replace("rule", name)).write_text(file.read_text())
        marks = s.judge(s.report(tmp_path), name)
        assert len(marks) == 6 and not marks["better than the small trader, t above 2"]  # the same account cannot be better than itself
        for file in tmp_path.glob(f"{name}-*.json"):
            file.unlink()


def test_the_forecaster_goes_to_school_and_sees_no_account(monkeypatch):
    seen = []

    async def chat(model, talk, form, context, **more):
        seen.append(talk[1]["content"])
        up = len(seen) < 3
        return json.dumps({symbol: {"why": "x", "chance": 70 if up else 20} for symbol in ("BTCUSDT", "ETHUSDT")})
    monkeypatch.setattr(s.forecaster, "chat", chat)
    n = 260
    rng = np.random.default_rng(1)
    close = 100 * np.exp(np.cumsum(rng.normal(0, 0.01, (2, n)), axis=1))
    opened = np.array([int((datetime(2026, 1, 1, tzinfo=timezone.utc) + timedelta(hours=4 * i)).timestamp() * 1000) for i in range(n)])
    history = History(opened, np.roll(close, 1, axis=1), close * 1.001, close * 0.999, close, np.ones((2, n)))
    done = asyncio.run(s.live(s.VARIANTS["forecaster"], history, 210))
    actions = [r["choices"]["BTCUSDT"]["action"] for r in done["rounds"]]
    assert actions[:2] == ["buy", "wait"] and actions[2] == "sell" and set(actions[3:]) == {"wait"}
    assert done["rounds"][0]["chances"] == {"BTCUSDT": 70, "ETHUSDT": 70}
    assert all("Your account" not in text and "Your earlier forecasts" in text for text in seen)


def test_forecast_skill_sees_who_can_see():
    begins, rng = s.FIRST, np.random.default_rng(2)
    market = rng.normal(0, 0.01, s.ROUNDS)
    growth = np.concatenate([[0.0], np.cumsum(np.log1p(market))])

    def account(chance):
        rounds = [{"candle": (begins + n * s.STEP).isoformat(), "chances": {"BTCUSDT": chance(n), "ETHUSDT": chance(n)}} for n in range(5, s.ROUNDS, 6)]
        return {(0, 0): {"market": market.tolist(), "rounds": rounds}}
    week = lambda n: growth[min(n + 1 + 42, s.ROUNDS)] - growth[n + 1]
    sees = s.forecast_skill(account(lambda n: 80 if week(n) > 0 else 20))
    wrong = s.forecast_skill(account(lambda n: 20 if week(n) > 0 else 80))
    assert sees["right"] == 1 and sees["skill"] > 0.6 and wrong["right"] == 0 and wrong["skill"] < -0.6
    assert sees["forecasts"] == 17 and sees["weeks"] == 3  # the last week of the part has no end
    assert s.forecast_skill(account(lambda n: 50))["right"] is None
    assert s.forecast_skill({(0, 0): {"market": market.tolist(), "rounds": [{"candle": begins.isoformat()}]}}) is None
