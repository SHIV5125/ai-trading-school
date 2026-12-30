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
    past[: 252 - o.LEAST + 1, 1] = np.nan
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
