"""A trader's brain: a small neural network that turns signals into a decision.

13 signals -> 8 hidden neurons -> 1 output between -1 (sell) and 1 (buy).
"""
from typing import NamedTuple

import numpy as np
from numba import njit

from app.traders.signals import MARKET_SIGNALS, SIGNALS

HIDDEN = 8
WEIGHTS = (len(SIGNALS) + 1) * HIDDEN + HIDDEN + 1  # 121
BUY_ABOVE = 0.3
SELL_BELOW = -0.1


class Style(NamedTuple):
    name: str
    description: str
    signals: tuple[int, ...]  # positions in SIGNALS this style can see

    @property
    def mask(self) -> np.ndarray:
        return np.isin(np.arange(len(SIGNALS)), self.signals)


STYLES = {
    "trend": Style("Trend", "Follows moves already under way", (1, 2, 3, 4, 5, 10, 11, 12)),
    "reversal": Style("Reversal", "Looks for overreactions", (0, 1, 6, 7, 10, 11, 12)),
    "volatility": Style("Volatility", "Watches calm, panic and volume", (0, 2, 7, 8, 9, 10, 11, 12)),
    "allround": Style("All-rounder", "Sees every signal", tuple(range(len(SIGNALS)))),
}
_MARKET = len(MARKET_SIGNALS)
_ROW = len(SIGNALS) + 1  # weights per hidden neuron, including its bias


@njit(cache=True)
def think(weights, mask, market, holding, open_profit, recent_results):
    """The network's output for one coin at one moment."""
    output = weights[WEIGHTS - 1]
    for neuron in range(HIDDEN):
        start = neuron * _ROW
        total = weights[start + _ROW - 1]
        for k in range(_MARKET):
            if mask[k]:
                total += weights[start + k] * market[k]
        total += (weights[start + _MARKET] * holding + weights[start + _MARKET + 1] * open_profit
                  + weights[start + _MARKET + 2] * recent_results)
        output += weights[_ROW * HIDDEN + neuron] * (total / (1 + abs(total)))
    return output / (1 + abs(output))


@njit(cache=True)
def decide(weights, masks, market, quantity, paid_price, close, recent_results):
    """Order for one coin: share of the account to buy, -1 to sell, 0 to do nothing.

    weights is (members, 121) and masks is (members, 13). Several members form a council: they all
    look at the same moment and their average opinion decides. A single trader is a council of one.
    """
    holding = quantity > 0
    open_profit = (close / paid_price - 1) * 10 if holding else 0.0
    output = 0.0
    for m in range(len(weights)):
        output += think(weights[m], masks[m], market, 1.0 if holding else 0.0, open_profit, recent_results)
    output /= len(weights)
    if not holding and output > BUY_ABOVE:
        return 0.5 * min(1.0, 0.4 + output)  # surer traders buy more
    if holding and output < SELL_BELOW:
        return -1.0
    return 0.0
