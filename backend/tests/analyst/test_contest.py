import asyncio
import json
import subprocess
from datetime import datetime, timedelta, timezone

import numpy as np
import pytest

from app.analyst import contest
from app.analyst.contest import CONTESTANTS, GROUP, SIMPLE, average, numbers, pick, report, score_day, simple_picks, t_value

COINS = [f"C{i}" for i in range(contest.COINS)]
GROUPS = [COINS[i : i + GROUP] for i in range(0, contest.COINS, GROUP)]
random = np.random.default_rng(1)
FACTS = {c: {k: float(random.normal(0, 0.05)) for k in ("4h", "1d", "1w", "1m")} | {"volume": 1.0, "daily": 0.04} for c in COINS}
CHANGES = {c: float(random.normal(0, 0.05)) for c in COINS}


def day(picks):
    return {"groups": GROUPS, "picks": {"x": picks}}


def candles(count, move=0.01):
    price = 100 * np.exp(np.cumsum(np.random.default_rng(2).normal(0, move, count)))
    return [[i, 0, 0, 0, str(p), 0, i, "10"] for i, p in enumerate(price)]


def test_perfect_opposite_and_partly_missing_picks():
    order = {c: rank for g in GROUPS for rank, c in enumerate(sorted(g, key=CHANGES.get))}
    perfect = {c: float((order[c] >= 15) - (order[c] < 5)) for c in COINS}
    good, bad = (score_day(day({c: sign * v for c, v in perfect.items()}), CHANGES)["x"] for sign in (1, -1))
    assert good["skill"] > 0.9 and good["profit"] > 0 and bad["skill"] == pytest.approx(-good["skill"]) and bad["profit"] < 0
    some = {c: v for c, v in CHANGES.items() if c not in ("C0", "C25")}
    assert score_day(day(perfect), some)["x"]["skill"] > 0.9


def test_coins_it_said_nothing_about_are_no_picks():
    best = {g[0]: 1.0 for g in GROUPS}  # one pick in each group instead of five
    picked = float(np.mean([CHANGES[g[0]] - np.mean([CHANGES[c] for c in g]) for g in GROUPS]))
    assert score_day(day({c: best.get(c, 0.0) for c in COINS}), CHANGES)["x"]["profit"] == pytest.approx(picked, abs=1e-5)
    assert score_day(day({c: -best.get(c, 0.0) for c in COINS}), CHANGES)["x"]["profit"] == 0  # it named only bad ones


def test_guessing_scores_zero_on_average():
    skill = []
    for _ in range(400):
        guess = {c: v for g in GROUPS for c, v in zip(random.permutation(g), [1.0] * 5 + [-1.0] * 5 + [0.0] * 10)}
        skill.append(score_day(day(guess), CHANGES)["x"]["skill"])
    assert abs(t_value(skill)) < 3.5 and 0.05 < np.std(skill) < 0.12


def test_answers_become_scores(monkeypatch):
    async def chat(*_):
        return json.dumps({"reason": "r", "best": ["C0", "C1", "C2", "C3", "C3"], "worst": ["C3", "C5", "C6", "C7", "C8"]})

    monkeypatch.setattr(contest, "chat", chat)
    scores = asyncio.run(pick("m", "", "", GROUPS[0]))
    assert (scores["C0"], scores["C3"], scores["C5"], scores["C9"]) == (1, 0, -1, 0)
    assert average([{"a": 1.0, "b": 0.0}, {"a": 0.0, "b": -1.0}]) == {"a": 0.5, "b": -0.5}


def test_numbers_leave_out_young_and_still_coins():
    assert numbers(candles(100)) is None and numbers(candles(181, 0.0001)) is None
    rows = candles(181)
    assert numbers(rows)["1d"] == pytest.approx(float(rows[-1][4]) / float(rows[-7][4]) - 1) and numbers(rows)["volume"] == pytest.approx(1)


def test_simple_rules_pick_five_on_each_side():
    for name in SIMPLE:
        values = list(simple_picks(GROUPS[0], FACTS, name).values())
        assert (values.count(1), values.count(-1)) == (5, 5)


def scored(days, skill):
    return {f"2027-01-{d:03}": {name: {"skill": skill + float(random.normal(0, 0.1)), "profit": 0.001} for name in [*CONTESTANTS, *SIMPLE]} for d in range(days)}


def test_no_verdict_before_thirty_days():
    assert "too early" in report(scored(29, 0.3)) and "PASS" not in report(scored(29, 0.3))
    assert "PASS" in report(scored(30, 0.3)) and "not shown" in report(scored(30, 0.0))
    late = scored(30, 0.0) | {f"2028-{d}": v for d, v in scored(30, 0.9).items()}
    assert "PASS" not in report(late)  # between the two looks only the first 30 days count


def test_a_whole_day_is_published_before_it_begins_and_scored_after(monkeypatch, tmp_path):
    run = lambda *command, at=tmp_path: subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", *command], cwd=at, check=True, capture_output=True, text=True).stdout
    for name in ("GIT_AUTHOR_NAME", "GIT_COMMITTER_NAME", "GIT_AUTHOR_EMAIL", "GIT_COMMITTER_EMAIL"):
        monkeypatch.setenv(name, "t")
    run("init", "-q", "--bare", "-b", "contest", "public")
    run("clone", "-q", "public", "copy")
    copy, clock = tmp_path / "copy", [datetime(2027, 1, 5, 5, 56, tzinfo=timezone.utc)]
    seen = []

    async def chat(model, instructions, facts, answer, form=None):
        seen.append((model, facts))
        coins = form["properties"]["best"]["items"]["enum"] if form else []
        return json.dumps({"reason": "Secret", "best": coins[:5], "worst": coins[-5:]}) if form else "Because."

    async def facts(_):
        return FACTS

    async def news(_):
        return "News\n- Secret headline"

    async def changes(coins, begins):
        assert begins == datetime(2027, 1, 5, 7, tzinfo=timezone.utc)  # 06:00 is less than five minutes away
        return CHANGES

    for name, value in (("chat", chat), ("gather_numbers", facts), ("headlines", news), ("price_changes", changes), ("now", lambda: clock[0])):
        monkeypatch.setattr(contest, name, value)
    asyncio.run(contest.main(copy, test=False))
    published = json.loads(run("show", "contest:days/2027-01-05.json", at=tmp_path / "public"))
    assert set(published["picks"]) == {*CONTESTANTS, *SIMPLE} and "Secret" not in json.dumps(published) and published["headlines"] == 1
    assert len(seen) == 8 * (1 + 1 + 3 + 3 + 1) and sum("Secret headline" in f for _, f in seen) == 8 and sum(m == contest.BIG for m, _ in seen) == 8
    count = len(seen)
    asyncio.run(contest.main(copy, test=False))  # the spare run does nothing
    assert len(seen) == count and run("rev-list", "--count", "contest", at=tmp_path / "public").strip() == "1"
    clock[0] += timedelta(days=1, hours=3)
    asyncio.run(contest.main(copy, test=False))
    assert set(json.loads(run("show", "contest:scores.json", at=tmp_path / "public"))) == {"2027-01-05"}
    assert "**1 days scored.**" in run("show", "contest:README.md", at=tmp_path / "public")


def test_without_headlines_the_reader_takes_no_part(monkeypatch):
    async def predict(name, *_):
        return dict.fromkeys(COINS, 0.0)

    async def facts(_):
        return FACTS

    async def nothing(_):
        return f"News\n{contest.NO_NEWS}"

    for name, value in (("predict", predict), ("gather_numbers", facts), ("headlines", nothing)):
        monkeypatch.setattr(contest, name, value)
    day = asyncio.run(contest.predict_day("2027-01-05"))
    assert day["headlines"] == 0 and "One AI with news" not in day["picks"] and {"One AI", "Debate"} <= set(day["picks"])
