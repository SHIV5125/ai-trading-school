"""Dates and rules of the test on big US news."""
from datetime import date

import numpy as np

from research import news_times as n


def test_half_past_eight_in_new_york_is_an_hour_later_in_winter():
    assert n.new_york(date(2024, 7, 5), 8, 30).hour == 12 and n.new_york(date(2024, 1, 5), 8, 30).hour == 13
    assert n.new_york(date(2024, 3, 9), 8, 30).hour == 13 and n.new_york(date(2024, 3, 10), 8, 30).hour == 12
    assert n.new_york(date(2024, 11, 2), 8, 30).hour == 12 and n.new_york(date(2024, 11, 3), 8, 30).hour == 13


def test_a_meeting_over_two_months_ends_in_the_second():
    old = "<h5>FAQs 2017 Jan/Feb 31-1 Meeting - 2017</h5> March 14-15 Meeting - 2017 <b>March 3</b> Conference Call - 2017"
    assert n.fed_days(old) == {date(2017, 2, 1), date(2017, 3, 15)}
    new = "2023 FOMC Meetings January 31-February 1 x 2024 FOMC Meetings January 30-31 Statement: March 19-20* Apr/May 30-1 August 22 (notation vote)"
    assert n.fed_days(new) == {date(2024, 1, 31), date(2024, 3, 20), date(2024, 5, 1)}


def test_every_rule_trades_only_what_it_says():
    at = {m: i for i, m in enumerate(n.MARKS)}
    price = np.full((3, 2, len(n.MARKS)), 100.0)
    price[0, :, at[15]] = 101.0  # rises at first, then a day later 10% more
    price[0, :, at[1455]] = 111.1
    price[1, :, at[15]] = 99.0
    price[2, :, at[-1440]] = 80.0  # rose the day before
    found = n.trades(price, np.array(["jobs", "inflation", "interest"]))
    assert np.allclose(found["rose at first, buy, a day"], [0.1 - n.COST, np.nan, np.nan], equal_nan=True)
    assert np.allclose(found["fell at first, buy, 4 hours"], [np.nan, 100 / 99 - 1 - n.COST, np.nan], equal_nan=True)
    assert np.allclose(found["buy the day before"], [-n.COST, -n.COST, 0.25 - n.COST]) and np.allclose(found["buy the day before the Fed"], [np.nan, np.nan, 0.25 - n.COST], equal_nan=True)


def test_a_rule_passes_only_with_skill_in_both_halves():
    rng = np.random.default_rng(1)
    usual, early = rng.normal(0, 0.03, 300), np.arange(200) < 100
    assert n.judge(rng.normal(0.02, 0.03, 200), usual, early)["passed"] and not n.judge(rng.normal(0, 0.03, 200), usual, early)["passed"]
    assert not n.judge(np.where(early, 0.05, -0.001) + rng.normal(0, 0.01, 200), usual, early)["passed"]
