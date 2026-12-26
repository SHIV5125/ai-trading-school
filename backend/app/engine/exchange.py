"""The fake exchange: fills orders, charges costs and enforces the risk rules.

Each candle goes through three steps, in this order:
  1. open_candle   fill orders placed earlier at the open price, then check stop losses
  2. close_candle  value the account; returns False when the trader must not trade
  3. place_order   the trader's decision, filled when the NEXT candle opens

Training and live trading call these same functions, so their results are comparable.
Compiled with Numba because training replays millions of candles.
"""
from enum import IntEnum
from typing import NamedTuple

import numpy as np
from numba import njit

from app.engine.rules import Rules

NEVER = -1


class Reason(IntEnum):
    TRADER_BUY = 0
    TRADER_SELL = 1
    STOP_LOSS = 2
    DROP_LIMIT = 3


class Account(NamedTuple):
    """Arrays so the compiled functions can update them in place."""

    # one value per coin
    quantity: np.ndarray
    paid_price: np.ndarray  # average price paid, costs included
    order: np.ndarray  # share of the account to buy; -1 sells; 0 is no order
    cooldown_until: np.ndarray
    # one value each, stored as arrays of length 1
    cash: np.ndarray
    equity: np.ndarray
    peak: np.ndarray  # restarts after a pause
    highest: np.ndarray  # never restarts, used for the worst drop
    worst_drop: np.ndarray
    recent_results: np.ndarray  # memory of the latest trades, from -1 (bad) to 1 (good)
    paused_until: np.ndarray
    trades: np.ndarray
    pauses: np.ndarray


class Fills(NamedTuple):
    """Log of every fill. Create with size 0 to skip logging."""

    candle: np.ndarray
    coin: np.ndarray
    reason: np.ndarray
    price: np.ndarray
    quantity: np.ndarray
    cash_change: np.ndarray
    count: np.ndarray


@njit(cache=True)
def new_account(coins, rules):
    cash = rules.start_cash
    return Account(
        np.zeros(coins), np.zeros(coins), np.zeros(coins), np.full(coins, NEVER, np.int64),
        np.full(1, cash), np.full(1, cash), np.full(1, cash), np.full(1, cash), np.zeros(1), np.zeros(1),
        np.full(1, NEVER, np.int64), np.zeros(1, np.int64), np.zeros(1, np.int64),
    )


@njit(cache=True)
def new_fills(size):
    return Fills(np.zeros(size, np.int64), np.zeros(size, np.int64), np.zeros(size, np.int64),
                 np.zeros(size), np.zeros(size), np.zeros(size), np.zeros(1, np.int64))


@njit(cache=True)
def _log(fills, candle, coin, reason, price, quantity, cash_change):
    n = fills.count[0]
    if n < len(fills.candle):
        fills.candle[n], fills.coin[n], fills.reason[n] = candle, coin, reason
        fills.price[n], fills.quantity[n], fills.cash_change[n] = price, quantity, cash_change
        fills.count[0] = n + 1


@njit(cache=True)
def _buy(account, rules, fills, candle, coin, price):
    share = min(account.order[coin], rules.max_position)
    spend = min(account.cash[0], account.equity[0] * share)
    if spend <= rules.min_order:
        return
    quantity = spend * (1 - rules.cost) / price
    account.quantity[coin] = quantity
    account.paid_price[coin] = spend / quantity
    account.cash[0] -= spend
    _log(fills, candle, coin, 0, price, quantity, -spend)


@njit(cache=True)
def _sell(account, rules, fills, candle, coin, price, reason):
    quantity = account.quantity[coin]
    received = quantity * price * (1 - rules.cost)
    result = received / (quantity * account.paid_price[coin]) - 1
    account.cash[0] += received
    account.quantity[coin] = 0.0
    account.trades[0] += 1
    account.recent_results[0] = 0.7 * account.recent_results[0] + 0.3 * max(-1.0, min(1.0, result * 10))
    _log(fills, candle, coin, reason, price, -quantity, received)


@njit(cache=True)
def open_candle(account, rules, fills, candle, opens, lows):
    """Fill waiting orders at the open, then sell anything that hits its stop loss."""
    for coin in range(len(account.quantity)):
        order = account.order[coin]
        if order < 0 and account.quantity[coin] > 0:
            _sell(account, rules, fills, candle, coin, opens[coin], 3 if candle <= account.paused_until[0] else 1)
        elif order > 0 and account.quantity[coin] == 0:
            _buy(account, rules, fills, candle, coin, opens[coin])
        account.order[coin] = 0.0
        if account.quantity[coin] > 0:
            stop_price = account.paid_price[coin] * (1 - rules.stop_loss)
            if lows[coin] <= stop_price:
                # If the price jumped straight past the stop, the worse open price is used.
                _sell(account, rules, fills, candle, coin, min(stop_price, opens[coin]), 2)
                account.cooldown_until[coin] = candle + rules.cooldown_candles


@njit(cache=True)
def close_candle(account, rules, candle, closes):
    """Value the account and apply the drop limit. Returns True when the trader may decide."""
    equity = account.cash[0]
    for coin in range(len(account.quantity)):
        equity += account.quantity[coin] * closes[coin] * (1 - rules.cost)
    account.equity[0] = equity
    account.highest[0] = max(account.highest[0], equity)
    account.peak[0] = max(account.peak[0], equity)
    account.worst_drop[0] = max(account.worst_drop[0], 1 - equity / account.highest[0])

    if candle <= account.paused_until[0]:
        account.peak[0] = equity
        return False
    if equity < account.peak[0] * (1 - rules.max_drop):
        account.paused_until[0] = candle + rules.pause_candles
        account.peak[0] = equity
        account.pauses[0] += 1
        account.order[:] = -1.0
        return False
    return True


@njit(cache=True)
def place_order(account, candle, coin, order):
    """Queue a decision for the next open. Buys during a cooldown are refused."""
    holding = account.quantity[coin] > 0
    if order > 0 and not holding and candle > account.cooldown_until[coin]:
        account.order[coin] = order
    elif order < 0 and holding:
        account.order[coin] = -1.0
