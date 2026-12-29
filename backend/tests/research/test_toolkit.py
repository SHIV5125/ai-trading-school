import numpy as np
import pytest

from research import toolkit
from research.toolkit import COST, DAYS, FIRST, judge, moves, newest_known, trade, unusual

random = np.random.default_rng(3)
STEPS = random.normal(0, 0.03, (2, DAYS))
OPENS = 100 * np.exp(np.cumsum(STEPS, axis=1))
date = lambda d: str(np.datetime64(FIRST + d, "D"))


def test_a_value_is_not_used_before_it_is_public():
    known = newest_known({date(10): 1.0, date(20): 2.0}, days_late=3)
    assert np.isnan(known[12]) and (known[13], known[22], known[23]) == (1, 1, 2)


def test_only_what_can_still_be_earned_counts():
    future = moves(OPENS, 1)
    assert future[0, 5] == pytest.approx(np.log(OPENS[0, 7] / OPENS[0, 6])) and np.isnan(future[:, -2:]).all()


def test_a_real_link_passes_and_noise_does_not():
    future = moves(OPENS, 1)
    noise = random.normal(size=(2, DAYS))
    assert judge(noise + 0.15 * np.nan_to_num(future) / 0.03, future)[1] and not judge(noise, future)[1]


def test_unusual_ignores_later_values():
    values = random.normal(size=DAYS)
    changed = values.copy()
    changed[500:] += 9
    assert np.array_equal(unusual(values)[:500], unusual(changed)[:500], equal_nan=True)


def test_costs_are_paid_on_every_change():
    flat = np.full((2, 100), 50.0)
    held = np.zeros((2, 100))
    held[:, 10:20] = 1
    assert trade(held, flat)[0] == pytest.approx((1 - COST) ** 2 - 1)


def test_the_exam_is_out_of_reach():
    assert toolkit.STOP == toolkit.day_of("2025-02-11")
