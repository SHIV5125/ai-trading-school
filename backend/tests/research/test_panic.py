import numpy as np
import pytest

from research import panic as p


def quiet(coins=6, hours=1400):
    luck = np.random.default_rng(4)
    close = 100 * np.exp(np.cumsum(luck.normal(0, 0.003, (coins, hours)), axis=1))
    return close, np.full((coins, hours), 1e6)


def world(close, dollars):
    fall, depth, rush, can = p.signs(close.astype(np.float32), dollars)
    names = np.array(["BTCUSDT"] + [f"C{k}" for k in range(1, len(close))])
    return p.World(names, np.c_[close[:, :1], close[:, :-1]], close, fall, depth, rush, can, np.zeros((len(close), 3000)))


def test_a_panic_is_seen_at_its_end_and_bought_one_hour_later():
    close, dollars = quiet()
    close[2, 1000:] *= 0.8  # falls by a fifth during hour 1000
    dollars[2, 1000] = 4e7
    w = world(close, dollars)
    assert p.panics(w, p.first_hour()).tolist() == [[2, 1000]]
    assert w.fall[2, 1000] == pytest.approx(np.log(0.8), abs=0.05) and w.rush[2, 1000] == pytest.approx(43 / 4, rel=0.01)
    dollars[2, 1000] = 1e6  # the same fall without a rush
    assert not len(p.panics(world(close, dollars), p.first_hour()))
    changed = close.copy()
    changed[:, 1001:] *= 3  # what comes later must not change what was known
    before, after = world(close, dollars), world(changed, dollars)
    for a, b in zip(before[3:7], after[3:7]):
        assert np.array_equal(a[:, :1001], b[:, :1001], equal_nan=True)


def test_what_a_trade_earns():
    close = np.full((3, 1400), 100.0)
    close[1, 1000:] = 80.0
    close[1, 1010:] = 88.0  # ten per cent up while it is held
    close[0, 1020:] = 101.0  # bitcoin one per cent up
    w = world(close + 0.0, np.full(close.shape, 1e6))
    w.open[1, 1001] = 80.0
    w.fees[1] = 0.0024  # buyers pay 0.24% a day
    trades = np.array([[1, 1000]])
    earned = p.paths(w, trades)
    cost = 0.003 + 0.0015 * 1.1 + 0.0007 * 2.01
    assert earned[0, -1] == pytest.approx(0.10 - 0.01 - 0.0024 - cost, abs=1e-6)
    daily = p.account(w, trades, earned).reshape(-1, 24).sum(1)
    assert daily.sum() == pytest.approx(0.05 * earned[0, -1]) and np.count_nonzero(daily) == 2  # from day 11 to day 12
    assert p.days_of(trades)[0] == (1000 - p.first_hour()) // 24


def test_never_more_than_twenty_at_once_and_never_the_same_coin_twice():
    shape = (31, 1400)
    fall = np.zeros(shape, np.float32)
    fall[1:, 1000:1003] = -0.2 - np.arange(30)[:, None] / 1000
    flat = np.full(shape, 100.0)
    w = p.World(np.array(["BTCUSDT"] + [f"C{k}" for k in range(30)]), flat, flat, fall, fall * 100, np.full(shape, 9.0), np.ones(shape, bool), np.zeros((31, 3000)))
    trades = p.panics(w, p.first_hour())
    assert len(trades) == 20 and set(trades[:, 1]) == {1000} and set(trades[:, 0]) == set(range(11, 31))  # the deepest falls
    other = p.blind(w, trades, np.random.default_rng(0))
    assert (other[:, 1] == trades[:, 1]).all() and (other[:, 0] != trades[:, 0]).any()
