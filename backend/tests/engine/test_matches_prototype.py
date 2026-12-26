"""The Python engine must make the same trades as the JavaScript prototype."""
import json
from pathlib import Path

import numpy as np
import pytest

from app.engine.exchange import Reason
from app.traders.brain import STYLES
from app.traders.signals import WARMUP, build_signals
from app.training.replay import Market, replay

REFERENCE = Path(__file__).with_name("prototype_reference.json")


def pair_trades(fills, time):
    """Turn single fills into finished trades (same shape as the reference) and open positions."""
    finished, bought = [], {}
    for candle, coin, reason, price, cash in zip(fills.candle, fills.coin, fills.reason, fills.price, fills.cash_change):
        if reason == Reason.TRADER_BUY:
            bought[coin] = (time[candle], price, cash)
        else:
            start, paid, spent = bought.pop(coin)
            finished.append([coin, start, paid, time[candle], price, cash + spent, reason])
    return finished, [[coin, start, paid] for coin, (start, paid, _) in sorted(bought.items())]


def compare_with_reference(path):
    """Checks every trader in the file. Returns how many trades were compared."""
    reference = json.loads(Path(path).read_text())
    table = np.array([reference["candles"][coin] for coin in ("BTC", "ETH")], dtype=float)
    time = table[0, :, 0]
    assert (time == table[1, :, 0]).all()
    opens, high, low, close, volume = (np.ascontiguousarray(table[:, :, k]) for k in range(1, 6))
    market = Market(opens, low, close, build_signals(high, close, volume))
    compared = 0
    for trader in reference["traders"]:
        weights = np.array(trader["weights"], dtype=float)
        result = replay(weights, STYLES[trader["style"]].mask, market, WARMUP, len(time), record=True)
        trades, still_open = pair_trades(result.fills, time)
        assert len(trades) == len(trader["trades"])
        if trades:
            np.testing.assert_allclose(trades, trader["trades"], rtol=1e-9, atol=1e-6)
        assert len(still_open) == len(trader["open"])
        if still_open:
            np.testing.assert_allclose(still_open, trader["open"], rtol=1e-9)
        assert result.account.pauses[0] == trader["pauses"]
        assert result.account.equity[0] == pytest.approx(trader["equity"], rel=1e-9)
        assert result.account.worst_drop[0] == pytest.approx(trader["worstDrop"], rel=1e-9)
        assert result.equity.sum() == pytest.approx(trader["curveSum"], rel=1e-9)
        compared += len(trades)
    return compared


def test_same_trades_as_prototype():
    assert compare_with_reference(REFERENCE) > 100
