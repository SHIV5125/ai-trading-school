"""The trading engine again, written for speed: one trader, one coin, no log.

The engine in app/engine is the one that counts, and live trading uses only that. This copy keeps every number in a
plain variable instead of an array, so evolution can practise on far more prices in the same time.
tests/training/test_fast.py checks that both give the same results. Change the engine first, then this.
"""
import numpy as np
from numba import njit

from app.traders.brain import BUY_ABOVE, HIDDEN, SELL_BELOW, WEIGHTS
from app.traders.signals import MARKET_SIGNALS, SIGNALS

_MARKET = len(MARKET_SIGNALS)
_ROW = len(SIGNALS) + 1


@njit(cache=True)
def race(weights, mask, opens, lows, closes, signals, rules, start, end):
    """(growth, worst drop, trades, timing edge). Growth and edge are logarithms. Prices are of one coin."""
    # Weights turned around, so all neurons are added up together. Signals this style cannot see get weight zero.
    seen, bias, own, out = np.zeros((_MARKET, HIDDEN)), np.zeros(HIDDEN), np.zeros((3, HIDDEN)), np.zeros(HIDDEN)
    for neuron in range(HIDDEN):
        row = neuron * _ROW
        for k in range(_MARKET):
            seen[k, neuron] = weights[row + k] if mask[k] else 0.0
        for k in range(3):
            own[k, neuron] = weights[row + _MARKET + k]
        bias[neuron], out[neuron] = weights[row + _ROW - 1], weights[_ROW * HIDDEN + neuron]
    total = np.zeros(HIDDEN)

    keep = 1 - rules.cost
    cash = equity = peak = highest = rules.start_cash
    quantity = paid = order = recent = worst_drop = invested = 0.0
    cooldown_until = paused_until = -1
    trades = 0
    for i in range(start, end):
        if quantity > 0:
            invested += quantity * closes[i - 1] / equity

        # Open: fill the waiting order, then check the stop loss.
        sell_price = 0.0
        if order < 0 and quantity > 0:
            sell_price = opens[i]
        elif order > 0 and quantity == 0:
            spend = min(cash, equity * min(order, rules.max_position))
            if spend > rules.min_order:
                quantity = spend * keep / opens[i]
                paid = spend / quantity
                cash -= spend
        order = 0.0
        if quantity > 0 and sell_price == 0.0:
            stop_price = paid * (1 - rules.stop_loss)
            if lows[i] <= stop_price:
                sell_price = min(stop_price, opens[i])
                cooldown_until = i + rules.cooldown_candles
        if sell_price > 0:
            received = quantity * sell_price * keep
            result = received / (quantity * paid) - 1
            cash += received
            quantity = 0.0
            trades += 1
            recent = 0.7 * recent + 0.3 * max(-1.0, min(1.0, result * 10))

        # Close: value the account and apply the drop limit.
        equity = cash + quantity * closes[i] * keep
        highest, peak = max(highest, equity), max(peak, equity)
        worst_drop = max(worst_drop, 1 - equity / highest)
        if i <= paused_until:
            peak = equity
            continue
        if equity < peak * (1 - rules.max_drop):
            paused_until, peak, order = i + rules.pause_candles, equity, -1.0
            continue

        # Decide.
        holding = quantity > 0
        if not holding and i <= cooldown_until:
            continue
        total[:] = bias
        for k in range(_MARKET):
            signal = signals[i, k]
            for neuron in range(HIDDEN):
                total[neuron] += seen[k, neuron] * signal
        profit = (closes[i] / paid - 1) * 10 if holding else 0.0
        output, held = weights[WEIGHTS - 1], 1.0 if holding else 0.0
        for neuron in range(HIDDEN):
            t = total[neuron] + (own[0, neuron] * held + own[1, neuron] * profit + own[2, neuron] * recent)
            output += out[neuron] * (t / (1 + abs(t)))
        output /= 1 + abs(output)
        if not holding and output > BUY_ABOVE:
            order = 0.5 * min(1.0, 0.4 + output)
        elif holding and output < SELL_BELOW:
            order = -1.0

    # What the same average investment would have earned without any timing.
    invested /= max(1, end - start - 1)
    steady = 0.0
    if invested > 0:
        for i in range(start + 1, end):
            steady += np.log(max(1e-6, 1 + invested * (closes[i] / closes[i - 1] - 1)))
    growth = np.log(max(equity, 1.0) / rules.start_cash)
    return growth, worst_drop, trades, growth - steady
