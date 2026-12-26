"""The fast copy of the engine must agree with the real one, whatever happens in the market."""
import numpy as np
import pytest

from app.engine.rules import Rules
from app.traders.brain import STYLES, WEIGHTS
from app.training.fast import race
from app.training.replay import Market, replay
from app.training.scoring import timing


@pytest.mark.parametrize("volatility", [0.004, 0.02, 0.06])
@pytest.mark.parametrize("rules", [Rules(), Rules(cooldown_candles=24, pause_candles=720), Rules(cost=0.0)])
def test_fast_copy_matches_the_real_engine(volatility, rules):
    random = np.random.default_rng(int(volatility * 1000))
    close = 100 * np.exp(np.cumsum(random.normal(0, volatility, (1, 4000)), axis=1))
    opens = np.concatenate([close[:, :1], close[:, :-1]], axis=1) * np.exp(random.normal(0, volatility / 4, (1, 4000)))
    low = np.minimum(opens, close) * (1 - np.abs(random.normal(0, volatility, (1, 4000))))
    market = Market(opens, low, close, random.normal(0, 1, (1, 4000, 10)))
    traded = paused = stopped = 0
    for n in range(80):
        weights, mask = random.normal(0, 0.7, WEIGHTS), list(STYLES.values())[n % 4].mask
        real = replay(weights, mask, market, 100, 4000, rules, record=True)
        edge, growth, trades = timing(weights[None], mask[None], market, rules, 100, 4000)
        fast = race(weights, mask, opens[0], low[0], close[0], market.signals[0], rules, 100, 4000)
        assert fast[2] == trades == real.account.trades[0]
        np.testing.assert_allclose(fast, (growth, real.account.worst_drop[0], trades, edge), rtol=1e-9, atol=1e-12)
        traded += trades
        paused += real.account.pauses[0]
        stopped += int((real.fills.reason == 2).sum())
    assert traded > 100
    if volatility == 0.06:
        assert paused > 10 and stopped > 10  # the test really covers pauses and stop losses
