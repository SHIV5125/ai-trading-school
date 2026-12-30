import numpy as np
import pytest

from research import published_timing as p

DAYS = np.arange("2000-01-03", "2003-12-31", dtype="datetime64[D]")
DAYS = DAYS[np.is_busday(DAYS)]
LUCK = np.random.default_rng(1)
SHARES, BONDS = LUCK.normal(0.0005, 0.01, len(DAYS)), np.full(len(DAYS), 0.0001)


def test_turn_of_month_owns_the_last_and_the_first_three_days():
    part = p.turn_of_month(DAYS, SHARES, BONDS)
    held = [str(d) for d in DAYS[(part == 1) & (DAYS >= np.datetime64("2001-01-20")) & (DAYS < np.datetime64("2001-02-20"))]]
    assert held == ["2001-01-31", "2001-02-01", "2001-02-02", "2001-02-05"]


def test_winter_is_november_to_april():
    part = p.winter(DAYS, SHARES, BONDS)
    assert {int(str(d)[5:7]) for d in DAYS[part == 1]} == {11, 12, 1, 2, 3, 4}


@pytest.mark.parametrize("rule", [p.ten_months, p.twelve_months, p.less_when_wild])
def test_monthly_rules_only_know_the_months_before(rule):
    cut = int(np.flatnonzero(DAYS >= np.datetime64("2002-06-01"))[0])
    changed = SHARES.copy()
    changed[cut:] = LUCK.normal(-0.01, 0.05, len(DAYS) - cut)
    end = int(np.flatnonzero(DAYS >= np.datetime64("2002-07-01"))[0])
    assert (rule(DAYS, SHARES, BONDS)[:end] == rule(DAYS, changed, BONDS)[:end]).all()
    assert (rule(DAYS, SHARES, BONDS)[end:] != rule(DAYS, changed, BONDS)[end:]).any()


def test_half_in_shares_all_the_time_has_no_alpha_and_costs_are_paid():
    mine, market = p.result(np.full(len(DAYS), 0.5), DAYS, SHARES, BONDS, cost=0.0)
    assert abs(p.alpha(mine, market).mean()) < 1e-4
    paid = p.result(p.turn_of_month(DAYS, SHARES, BONDS), DAYS, SHARES, BONDS, 0.0)[0] - p.result(p.turn_of_month(DAYS, SHARES, BONDS), DAYS, SHARES, BONDS, 0.001)[0]
    assert paid[5] == pytest.approx(0.002, rel=0.05)
