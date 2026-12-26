"""Timing skill: what a trader earned beyond simply holding the same amount of coins all the time.

A trader that was 20% invested on average is compared with someone who kept exactly 20% invested throughout.
Sitting in cash scores zero, riding a rising market scores zero, and being in at the right moments scores above zero.
Trading costs are included for the trader and not for the comparison, so luck has to beat the costs too.
"""
import numpy as np
from numba import njit, prange

from app.engine.exchange import close_candle, new_account, new_fills, open_candle, place_order
from app.traders.brain import decide
from app.training.fast import race

TOO_FEW_TRADES = 0.3  # taken off for fewer than 2 trades, as in the first scoring method


@njit(cache=True)
def timing(weights, masks, market, rules, start, end):
    """(edge, growth, trades) of one trader. Edge and growth are logarithms, so 0.1 is about 10%."""
    coins = len(market.close)
    account, fills = new_account(coins, rules), new_fills(0)
    invested = np.zeros(coins)  # share of the account in each coin, summed over all candles
    for i in range(start, end):
        if i > start:
            for coin in range(coins):
                invested[coin] += account.quantity[coin] * market.close[coin, i - 1] / account.equity[0]
        open_candle(account, rules, fills, i, market.open[:, i], market.low[:, i])
        if close_candle(account, rules, i, market.close[:, i]):
            for coin in range(coins):
                order = decide(weights, masks, market.signals[coin, i], account.quantity[coin],
                               account.paid_price[coin], market.close[coin, i], account.recent_results[0])
                place_order(account, i, coin, order)
    invested /= max(1, end - start - 1)
    holding = 0.0
    for i in range(start + 1, end):
        change = 0.0
        for coin in range(coins):
            change += invested[coin] * (market.close[coin, i] / market.close[coin, i - 1] - 1)
        holding += np.log(max(1e-6, 1 + change))
    growth = np.log(max(account.equity[0], 1.0) / rules.start_cash)
    return growth - holding, growth, account.trades[0]


@njit(cache=True, parallel=True)
def timing_table(brains, mask, market, lessons, rules):
    """Timing edge of every brain on every lesson."""
    scores = np.zeros((len(brains), len(lessons)))
    for b in prange(len(brains)):
        for n in range(len(lessons)):
            _, _, trades, edge = race(brains[b], mask, market.open[0], market.low[0], market.close[0],
                                      market.signals[0], rules, lessons[n, 0], lessons[n, 1])
            scores[b, n] = edge - (TOO_FEW_TRADES if trades < 2 else 0.0)
    return scores
