import numpy as np
import pytest

from research import one_trader as o


def test_how_long_a_proof_takes():
    assert o.years_needed(0.96) == pytest.approx(16) and o.smallest_profit(0.36, 144) == pytest.approx(0.1152)


def test_every_skill_gets_the_same_risk_and_never_more_money_than_there_is():
    luck = np.random.default_rng(3)
    past = np.stack([luck.normal(0, 0.02, 252), luck.normal(0, 0.01, 252)], 1)
    calm, wild = o.shares_of(past, 0.02), o.shares_of(past, 5.0)
    assert calm[1] / calm[0] == pytest.approx(2, rel=0.15) and calm.sum() < 1
    assert wild.sum() == pytest.approx(1) and wild[1] / wild[0] == pytest.approx(calm[1] / calm[0])
    past[: 252 - o.DAILY.least + 1, 1] = np.nan
    assert o.shares_of(past)[1] == 0  # too new
    assert o.shares_of(np.zeros((252, 2))).sum() == 0


def test_the_future_is_never_used():
    skills = o.made_up(3, 0.5, 0, 3, np.random.default_rng(4))
    changed = skills.copy()
    changed[400:] = 0.05
    assert (o.one_account(skills)[:400] == o.one_account(changed)[:400]).all()


def test_several_separate_skills_are_better_than_one_and_no_skill_stays_none():
    luck = np.random.default_rng(5)
    average = lambda number, each, alike=0.0: np.mean([o.quality(o.one_account(o.made_up(number, each, alike, 11, luck))[o.YEAR :]) for _ in range(25)])
    one, four, alike, none = average(1, 0.5), average(4, 0.5), average(4, 0.5, 0.95), average(4, 0.0)
    assert four > 1.6 * one and alike < 1.35 * one + 0.1 and none < 0.1


def months(number, each, years, luck):
    return luck.normal(each / 12**0.5, 1, (years * 12, number)) * 0.10 / 12**0.5


def test_a_team_passes_only_when_its_skills_go_on_after_they_became_known():
    luck, passed = np.random.default_rng(6), {"real": 0, "none": 0, "dead": 0}
    for _ in range(12):
        real, none = months(6, 0.6, 30, luck), months(6, 0.0, 30, luck)
        dead = none.copy()
        dead[:60] += 0.02  # very good, but only before anybody could know it
        for name, skills in (("real", real), ("none", none), ("dead", dead)):
            passed[name] += all(o.judge(skills, list("abcdef"), [60] * 6)[0].values())
    assert passed["real"] >= 8 and passed["none"] == 0 and passed["dead"] == 0


def test_one_lucky_skill_does_not_carry_a_team():
    luck = np.random.default_rng(7)
    skills = months(5, 0.0, 30, luck)
    skills[:, 0] = months(1, 2.5, 30, luck)[:, 0]
    marks, text = o.judge(skills, ["star", "b", "c", "d", "e"], [36] * 5)
    assert not marks["without its best skill"] and "without star" in text


def test_a_skill_joins_on_the_day_it_became_known():
    skills = np.full((120, 3), 0.001) + np.random.default_rng(8).normal(0, 0.01, (120, 3))
    early, late = o.judge(skills, list("abc"), [40, 40, 40])[1], o.judge(skills, list("abc"), [40, 40, 100])[1]
    assert early.startswith("7 years") and late.startswith("2 years")  # counting begins when three skills are public
