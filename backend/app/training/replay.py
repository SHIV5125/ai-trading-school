"""Runs one trader through a stretch of price history."""
from typing import NamedTuple

import numpy as np
from numba import njit

from app.engine.exchange import Account, Fills, close_candle, new_account, new_fills, open_candle, place_order
from app.engine.rules import Rules
from app.traders.brain import decide


class Market(NamedTuple):
    """Prices are (coins, candles). Signals are (coins, candles, 10)."""

    open: np.ndarray
    low: np.ndarray
    close: np.ndarray
    signals: np.ndarray


class Replay(NamedTuple):
    account: Account
    fills: Fills
    equity: np.ndarray  # account value after each candle; empty when not recorded


@njit(cache=True)
def run(weights, masks, market, rules, start, end, account, fills, equity):
    coins = len(account.quantity)
    for i in range(start, end):
        open_candle(account, rules, fills, i, market.open[:, i], market.low[:, i])
        may_trade = close_candle(account, rules, i, market.close[:, i])
        if len(equity):
            equity[i - start] = account.equity[0]
        if may_trade:
            for coin in range(coins):
                order = decide(weights, masks, market.signals[coin, i], account.quantity[coin],
                               account.paid_price[coin], market.close[coin, i], account.recent_results[0])
                place_order(account, i, coin, order)


@njit(cache=True)
def run_orders(orders, market, rules, start, end, account, fills, equity):
    coins = len(account.quantity)
    for i in range(start, end):
        open_candle(account, rules, fills, i, market.open[:, i], market.low[:, i])
        may_trade = close_candle(account, rules, i, market.close[:, i])
        if len(equity):
            equity[i - start] = account.equity[0]
        if may_trade:
            for coin in range(coins):
                place_order(account, i, coin, orders[coin, i])


def follow(orders: np.ndarray, market: Market, start: int, end: int, rules: Rules = Rules(), record: bool = False) -> Replay:
    """Like replay, for decisions that were made earlier. Orders are (coins, candles): 0.35 buys, -1 sells, 0 waits."""
    account = new_account(len(market.open), rules)
    fills = new_fills(2 * len(market.open) * (end - start) if record else 0)
    equity = np.zeros(end - start if record else 0)
    run_orders(orders, market, rules, start, end, account, fills, equity)
    used = fills.count[0]
    return Replay(account, Fills(*(column[:used] for column in fills[:-1]), fills.count), equity)


def replay(weights: np.ndarray, mask: np.ndarray, market: Market, start: int, end: int,
           rules: Rules = Rules(), record: bool = False) -> Replay:
    """Trade candles start to end-1. Recording keeps every fill and the account value over time.

    Pass one brain (121 weights, 13-value mask) or a council (one row per member).
    """
    weights, mask = np.atleast_2d(weights), np.atleast_2d(mask)
    coins = len(market.open)
    account = new_account(coins, rules)
    fills = new_fills(2 * coins * (end - start) if record else 0)
    equity = np.zeros(end - start if record else 0)
    run(weights, mask, market, rules, start, end, account, fills, equity)
    used = fills.count[0]
    return Replay(account, Fills(*(column[:used] for column in fills[:-1]), fills.count), equity)
