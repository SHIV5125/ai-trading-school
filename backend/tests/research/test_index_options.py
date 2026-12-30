import numpy as np
import pytest

from research import index_options as x

CALLS = {90.0: 11.0, 95.0: 7.0, 100.0: 4.0, 105.0: 2.0, 110.0: 1.0, 115.0: 0.5}
PUTS = {85.0: 0.5, 90.0: 1.0, 95.0: 2.0, 100.0: 4.0, 105.0: 7.0}


def profit(name, end):
    return x.trade(x.STRATEGIES[name], PUTS, CALLS, end, costs=0.0) * 100


def test_profit_by_hand():
    assert x.middle(PUTS, CALLS) == (100.0, 100.0, 8.0)
    assert profit("short straddle", 100) == pytest.approx(8) and profit("short straddle", 120) == pytest.approx(-12)
    assert profit("long straddle", 120) == pytest.approx(12)
    # one straddle away is 108 and 92: the nearest strikes are 110 and 90, two away are 115 and 85
    assert profit("short strangle", 100) == pytest.approx(2) and profit("iron condor", 150) == pytest.approx(1 - 5)
    assert profit("bull call spread", 150) == pytest.approx(10 - 3) and profit("bear put spread", 50) == pytest.approx(10 - 3)
    assert profit("bull put spread", 150) == pytest.approx(3) and profit("bear call spread", 50) == pytest.approx(3)


def test_costs_always_hurt_and_missing_strikes_are_refused():
    for name, legs in x.STRATEGIES.items():
        for end in (80, 100, 130):
            assert x.trade(legs, PUTS, CALLS, end) < x.trade(legs, PUTS, CALLS, end, costs=0.0)
    assert x.trade(x.STRATEGIES["iron condor"], PUTS, {k: v for k, v in CALLS.items() if k < 115}, 100) is None
    assert x.trade(x.STRATEGIES["short straddle"], {}, CALLS, 100) is None


def test_a_strike_that_is_not_far_enough_is_a_loss_when_judged_harshly():
    few = {k: v for k, v in PUTS.items() if k > 85}
    assert x.trade(x.STRATEGIES["iron condor"], few, CALLS, 100) is None
    assert x.trade(x.STRATEGIES["iron condor"], few, CALLS, 100, harsh=True) == pytest.approx(-0.08)
    assert x.trade(x.STRATEGIES["iron condor"], PUTS, CALLS, 100, harsh=True) == x.trade(x.STRATEGIES["iron condor"], PUTS, CALLS, 100)


def test_the_index_is_taken_out():
    luck = np.random.default_rng(0)
    index = luck.normal(0.01, 0.05, 300)
    assert abs(x.alone(0.5 * index + luck.normal(0, 0.01, 300), index)) < 3 < x.alone(0.5 * index + 0.01 + luck.normal(0, 0.01, 300), index)


def test_radar():
    assert [x.radar(*a) for a in ((3, 2, 1, True), (3, 2, 1, False), (1, 2, 3, True), (1, 2, 3, False), (2, 1, 3, True), (2, 1, 3, False))] == [
        "bull put spread", "bull call spread", "bear call spread", "bear put spread", "iron condor", "long straddle"]


def test_a_moved_last_day_is_found():
    o = x.Options.__new__(x.Options)
    day = np.array(["2008-11-26", "2008-11-26", "2008-11-28", "2008-11-28"], "datetime64[D]")
    expiry = np.array(["2008-11-27"] * 4, "datetime64[D]")
    o.day, o.expiry, o.strike, o.call = day, expiry, np.array([100.0] * 4), np.array([False, True] * 2)
    o.close, o.volume, o.settle = np.array([3.0, 4.0, 0.5, 2.5]), np.full(4, 50.0), np.zeros(4)
    o.days = np.unique(day)
    o.parts = {int(d.astype(int)) * 100_000 + int(expiry[0].astype(int)): slice(2 * i, 2 * i + 2) for i, d in enumerate(o.days)}
    o.last = {int(expiry[0].astype(int)): int(day[-1].astype(int))}
    assert str(o.last_day(expiry[0])) == "2008-11-28" and o.end(expiry[0]) == pytest.approx(102.0) and o.months() == [expiry[0]]
