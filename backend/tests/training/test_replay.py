"""A trader must never be influenced by prices from the future."""
import numpy as np

from app.traders.brain import STYLES, WEIGHTS
from app.traders.signals import WARMUP, build_signals
from app.training.replay import Market, replay

CUT, END = 900, 1200


def made_up_market(changed_after=None):
    random = np.random.default_rng(1)
    close = 100 * np.exp(np.cumsum(random.normal(0, 0.02, (2, END)), axis=1))
    volume = random.uniform(1, 10, (2, END))
    if changed_after:
        close[:, changed_after:] *= 3
        volume[:, changed_after:] *= 9
    opens = np.concatenate([close[:, :1], close[:, :-1]], axis=1)
    if changed_after:
        opens[:, changed_after] = close[:, changed_after]
    high, low = np.maximum(opens, close) * 1.01, np.minimum(opens, close) * 0.99
    return Market(opens, low, close, build_signals(high, close, volume))


def test_changing_the_future_changes_nothing_before_it():
    real, changed = made_up_market(), made_up_market(changed_after=CUT)
    np.testing.assert_array_equal(real.signals[:, :CUT], changed.signals[:, :CUT])
    random, trades = np.random.default_rng(2), 0
    for style in STYLES.values():
        for _ in range(5):
            weights = random.normal(0, 0.7, WEIGHTS)
            a = replay(weights, style.mask, real, WARMUP, END, record=True)
            b = replay(weights, style.mask, changed, WARMUP, END, record=True)
            np.testing.assert_array_equal(a.equity[: CUT - WARMUP], b.equity[: CUT - WARMUP])
            before = a.fills.candle < CUT
            np.testing.assert_array_equal(a.fills.price[before], b.fills.price[b.fills.candle < CUT])
            trades += before.sum()
    assert trades > 50  # otherwise this test proves nothing


def test_money_adds_up():
    market, random = made_up_market(), np.random.default_rng(3)
    for _ in range(10):
        result = replay(random.normal(0, 0.7, WEIGHTS), STYLES["allround"].mask, market, WARMUP, END, record=True)
        assert np.isclose(result.account.cash[0], 10_000 + result.fills.cash_change.sum(), rtol=1e-12)
        assert result.account.cash[0] >= 0
