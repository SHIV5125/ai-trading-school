"""The judge of the 449 public strategies, on made-up trades with known answers."""
import numpy as np

from research import public_strategies as run
from research import public_strategies_judge as judge


def test_strange_programs_are_not_run():
    assert run.why_not("from pynecore.lib import open, input\nx = open") == ""
    assert run.why_not("from lib.TradingView.ta import v12 as ta") == ""
    for bad in ("import os", "import subprocess as s", "x = open('a')", "eval('1')", "from pynecore.lib import close\nclose.__class__", "getattr(1, 'a')", "x = ("):
        assert run.why_not(bad)


def test_gains_and_costs_of_simple_trades():
    close = np.array([100.0, 110, 121, 100, 100])
    trades = np.array([[1, 3, 100, 110, 2.0], [4, 4, 100, 90, -1]])  # buy at 100 in candle 1, sell at 110 in candle 3; then a bet on a fall
    gain, moved, own = judge.bars(trades, 100, close)
    assert np.allclose(gain, [0, 0.10, 0.10, -11 / 121, 0])
    assert np.allclose(np.prod(1 + gain), 1.10)
    assert np.allclose(moved, [0, 1, 0, 110 / 121, 0]) and own.tolist() == [0, 1, 1, 1, 0]
    gain, moved, own = judge.bars(trades, 100, close, only_buys=False)
    assert np.isclose(gain[4], 0.10) and np.isclose(moved[4], 1.9) and own[4] == -1


def test_an_open_trade_counts_until_the_end():
    gain, moved, own = judge.bars(np.array([[2, 4, 50, 80, 1.0]]), 50, np.array([50.0, 50, 60, 80]))
    assert np.allclose(gain, [0, 0, 0.2, 80 / 60 - 1]) and moved.sum() == 1 and own.tolist() == [0, 0, 1, 1]


def test_trades_that_change_with_later_candles_are_noticed():
    whole = np.array([[1, 3, 10, 11, 1.0], [5, 8, 10, 12, 1], [12, 15, 9, 9, 1]])
    assert judge.same_past(whole, whole[:2], 10)
    assert judge.same_past(whole, np.vstack([whole[:2], [9, 9, 1, 1, 1]]), 10)  # closed by the cut itself
    assert not judge.same_past(whole, whole[1:2], 10)
    assert not judge.same_past(whole, whole[:2] * [1, 1, 1.01, 1, 1], 10)


def made_up(skill: float):
    rng = np.random.default_rng(5)
    n, count = judge.WEEK * 300, 40
    market = rng.normal(0.0002, 0.012, (2, n))
    own = (np.repeat(rng.random((count, 2, n // 30)), 30, axis=-1) > 0.5).astype(float)
    moved = np.abs(np.diff(own, axis=-1, prepend=0))
    gross = own * market + own * skill / judge.YEAR
    return gross, gross - judge.COST * moved, own, moved, market


def test_the_judge_finds_skill_and_not_luck():
    starts = [60, 120, 180, 240]
    for skill, expected in ((0.0, False), (3.0, True)):
        gross, net, own, _, market = made_up(skill)
        found = judge.questions(gross, net, own, market, 150, starts)
        assert [found[q]["passed"] for q in ("vote", "best so far", "single")] == [expected] * 3


def test_wrong_dates_destroy_skill():
    *_, own, moved, market = made_up(0)
    assert not any(r["passed"] for _ in range(5) for r in judge.on_wrong_dates(own, moved, market, 150, [60, 120, 180, 240], False).values())


def test_a_day_is_found_under_both_names_and_failures_say_where():
    assert run.also_called("1D") == ("1D", "D") and run.also_called("1M") == ("1M", "M") and run.also_called("15") == ("15",)
    error = 'Traceback (most recent call last):\n  File "/tmp/a/runner.py", line 7, in run\n    go()\n  File "/x/orders.py", line 90, in go\nDecimalInvalidError: division by zero\n'
    assert run.what_failed(error) == "DecimalInvalidError: division by zero [runner.py:7 > orders.py:90]" and run.what_failed("") == "stopped []"
