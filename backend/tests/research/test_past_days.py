import json

import numpy as np
import pytest

from app.analyst import contest
from research import past_days
from research.past_days import COINS, GROUP, NEEDED


def market(hours: int = NEEDED + 60, coins: int = COINS + 10) -> dict[str, np.ndarray]:
    rng = np.random.default_rng(3)
    prices = {}
    for k in range(coins):
        close = 100 * np.exp(np.cumsum(rng.normal(0, 0.01, hours)))
        prices[f"C{k}"] = np.stack([np.r_[100, close[:-1]], close, np.full(hours, 1000.0 + k)], axis=1)
    return prices


def test_a_question_uses_nothing_from_the_future():
    prices, known = market(), NEEDED + 10
    before = past_days.question("2026-05-01", prices, known)
    for table in prices.values():
        table[known:] *= 7
    assert past_days.question("2026-05-01", prices, known) == before
    assert len(before["facts"]) == COINS and sorted(c for g in before["groups"] for c in g) == sorted(before["facts"])


def test_the_table_has_the_numbers_of_the_contest():
    prices, known = market(), NEEDED + 10
    coin, facts = next(iter(past_days.question("2026-05-01", prices, known)["facts"].items()))
    close = prices[coin][:known, 1]
    assert facts["4h"] == pytest.approx(close[-1] / close[-5] - 1, abs=1e-5) and facts["1w"] == pytest.approx(close[-1] / close[-169] - 1, abs=1e-5)
    assert facts["volume"] == pytest.approx(1, abs=1e-5)


def test_young_halted_and_little_traded_coins_are_left_out():
    prices, known = market(), NEEDED + 10
    prices["C169"][:known - 100] = np.nan  # listed four days ago
    prices["C168"][known - 5 :] = np.nan  # stopped trading
    facts = past_days.question("2026-05-01", prices, known)["facts"]
    assert not {"C169", "C168", "C0", "C7"} & set(facts) and "C8" in facts


def test_a_vanished_coin_counts_with_its_last_price():
    table = np.ones((40, 3))
    table[10, 0], table[34, 0] = 2, 3
    gone = table.copy()
    gone[20:], gone[19, 1] = np.nan, 0.5
    assert past_days.outcome(["A", "B"], {"A": table, "B": gone}, 10) == {"A": 0.5, "B": -0.75}


def test_answers_of_a_thinking_model_are_understood_or_refused():
    coins = [f"C{k}" for k in range(GROUP)]
    good = json.dumps({"reason": "x", "best": coins[:5], "worst": coins[5:10]})
    for text in (good, f"```json\n{good}\n```", f"Sure. {good}"):
        assert sum(abs(v) for v in past_days.understand(text, coins).values()) == 10
    for best, worst in ((coins[:4], coins[5:10]), (coins[:5], coins[4:9]), (["DOGE", *coins[:4]], coins[5:10])):
        with pytest.raises(ValueError):
            past_days.understand(json.dumps({"best": best, "worst": worst}), coins)
    with pytest.raises(ValueError):
        past_days.understand("I cannot decide.", coins)


def test_an_unreadable_answer_is_asked_again_and_then_left_out(monkeypatch):
    seen, coins = [], [f"C{k}" for k in range(2 * GROUP)]

    async def ask(model, table, group, again):
        seen.append(again)
        if group[0] == "C0":
            raise ValueError("no picks")
        return {c: float(k < 5) - float(k > 14) for k, c in enumerate(group)}

    monkeypatch.setattr(past_days, "ask", ask)
    facts = {c: {"4h": 0, "1d": 0, "1w": 0, "1m": 0, "volume": 1, "daily": 0.03} for c in coins}
    result = past_days.asyncio.run(past_days.ask_day("m", {"date": "d", "groups": [coins[:GROUP], coins[GROUP:]], "facts": facts}))
    assert seen == [False, True, False] and result["left_out"] == 1 and result["picks"]["C0"] == 0 and result["picks"]["C20"] == 1


def test_the_fast_scores_are_the_contest_scores_and_the_test_can_tell_skill_from_luck():
    rng = np.random.default_rng(5)
    changes = rng.normal(0, 0.05, (289, COINS // GROUP, GROUP))
    truth = past_days.standard(np.argsort(np.argsort(changes)).astype(float))
    places = np.argsort(np.argsort(rng.normal(size=changes.shape)))
    picks = (places >= 15).astype(float) - (places < 5)
    names = np.array([f"C{k}" for k in range(COINS)]).reshape(-1, GROUP)
    day = {"groups": names.tolist(), "picks": {"it": dict(zip(names.ravel(), picks[0].ravel()))}}
    assert contest.score_day(day, dict(zip(names.ravel(), changes[0].ravel())))["it"]["skill"] == pytest.approx(past_days.fast_scores(picks, truth)[0], abs=1e-4)
    coins = np.broadcast_to(np.arange(COINS).reshape(-1, GROUP), changes.shape)
    blind, size, found = past_days.check(changes, coins)
    assert blind <= 0.01 and found >= 0.9 and size <= 0.03


def test_nothing_is_judged_before_every_day_is_answered(tmp_path, capsys):
    rng, names = np.random.default_rng(1), [f"C{k}" for k in range(COINS)]
    days = past_days.dates()
    groups = [names[i : i + GROUP] for i in range(0, COINS, GROUP)]
    facts = {c: {"1w": k / 100, "1d": -k / 100} for k, c in enumerate(names)}
    (tmp_path / "questions.jsonl").write_text("".join(json.dumps({"date": d, "groups": groups, "facts": facts}) + "\n" for d in days))
    (tmp_path / "answers.jsonl").write_text("".join(json.dumps({"date": d, "changes": dict(zip(names, rng.normal(size=COINS)))}) + "\n" for d in days))
    (tmp_path / "answers_week.jsonl").write_text("".join(json.dumps({"date": d, "changes": dict(zip(names, rng.normal(size=COINS)))}) + "\n" for d in days[:-7]))
    with pytest.raises(SystemExit, match="Too early"):
        past_days.judge(tmp_path)
    assert len(days) == 289 and "skill +" not in capsys.readouterr().out and not (tmp_path / "result.json").exists()
    answers = {a["date"]: a["changes"] for a in past_days.read(tmp_path, "answers")}
    for name in past_days.MODELS.values():
        (tmp_path / "picks" / name).mkdir(parents=True)
        for d in days:
            picks = {}
            for group in groups:  # the big AI knows the answers, the others guess
                order = sorted(group, key=answers[d].get) if name == "gpt-oss-20b" else list(rng.permutation(group))
                picks |= {str(c): float(k >= 15) - float(k < 5) for k, c in enumerate(order)}
            (tmp_path / "picks" / name / f"{d}.json").write_text(json.dumps({"picks": picks, "left_out": 0, "seconds": 1}))
    past_days.judge(tmp_path)
    result = json.loads((tmp_path / "result.json").read_text())
    assert [result[n]["passed"] for n in past_days.MODELS.values()] == [False, False, True] and result["gpt-oss-20b"]["skill"] > 0.8
    assert not any(result[n]["week"]["passed"] for n in past_days.MODELS.values())  # it knew the days, not the weeks


def test_when_the_ai_is_stopped_the_finished_days_are_saved(monkeypatch, tmp_path):
    days, saved = [{"date": "2026-03-15"}, {"date": "2026-03-16"}], []

    async def ask_day(model, day):
        if day["date"].endswith("16"):
            raise past_days.httpx.ReadError("gone")
        return {"picks": {}, "left_out": 0, "seconds": 1}

    monkeypatch.setattr(past_days, "read", lambda folder, name: days)
    monkeypatch.setattr(past_days, "ask_day", ask_day)
    monkeypatch.setattr(past_days, "stay_awake", lambda: None)
    monkeypatch.setattr(past_days, "save", lambda folder, message: saved.append(sorted(f.name for f in folder.rglob("*.json"))))
    with pytest.raises(SystemExit):
        past_days.ask_all("qwen3.5:4b", tmp_path, "0/1", 60)
    assert saved == [["2026-03-15.json"]]


def test_a_week_is_a_week_and_overlapping_days_do_not_count_as_many():
    table = np.ones((200, 3))
    table[10, 0], table[34, 0], table[178, 0] = 2, 3, 5
    assert past_days.outcome(["A"], {"A": table}, 10) == {"A": 0.5} and past_days.outcome(["A"], {"A": table}, 10, 24 * 7) == {"A": 1.5}
    slow = np.repeat(np.random.default_rng(4).normal(0.3, 1, 20), 14)  # the same luck for 14 days in a row looks strong only when every day counts
    assert past_days.strength(list(slow), 1) > 2 * past_days.strength(list(slow), 14) > 0
    assert past_days.strength([1.0, 3.0, 5.0, 7.0, 100.0], 2) == pytest.approx(past_days.t_value([2.0, 6.0]))
