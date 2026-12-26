"""Exchange rules checked against numbers worked out by hand."""
import numpy as np
import pytest

from app.engine.exchange import Reason, close_candle, new_account, new_fills, open_candle, place_order
from app.engine.rules import Rules

FREE = Rules(cost=0.0)


def prices(*values):
    return np.array(values, dtype=float)


def buy_one_coin(rules, share=0.5, price=100.0):
    """Account that bought its only coin at the open of candle 1."""
    account, fills = new_account(1, rules), new_fills(20)
    place_order(account, 0, 0, share)
    open_candle(account, rules, fills, 1, prices(price), prices(price))
    return account, fills


def test_buy_pays_costs():
    account, _ = buy_one_coin(Rules(cost=0.01))
    assert account.cash[0] == 5000
    assert account.quantity[0] == pytest.approx(49.5)  # $5,000 minus 1%, at $100
    close_candle(account, Rules(cost=0.01), 1, prices(100))
    assert account.equity[0] == pytest.approx(5000 + 4950 * 0.99)  # selling would cost 1% too


def test_order_waits_for_the_next_open():
    account, fills = new_account(1, FREE), new_fills(5)
    place_order(account, 0, 0, 0.5)
    assert account.quantity[0] == 0
    open_candle(account, FREE, fills, 1, prices(120), prices(120))
    assert fills.price[0] == 120


def test_trader_cannot_exceed_the_position_limit():
    account, _ = buy_one_coin(FREE, share=5.0)
    assert account.cash[0] == 5000


def test_stop_loss_sells_at_the_stop_price():
    account, fills = buy_one_coin(FREE)
    open_candle(account, FREE, fills, 2, prices(95), prices(90))
    assert fills.price[1] == pytest.approx(92)
    assert fills.reason[1] == Reason.STOP_LOSS
    assert account.cash[0] == pytest.approx(9600)


def test_price_gap_below_the_stop_gets_the_worse_price():
    account, fills = buy_one_coin(FREE)
    open_candle(account, FREE, fills, 2, prices(80), prices(75))
    assert fills.price[1] == 80


def test_no_rebuying_during_the_cooldown():
    account, fills = buy_one_coin(FREE)
    open_candle(account, FREE, fills, 2, prices(90), prices(90))
    place_order(account, 8, 0, 0.5)
    assert account.order[0] == 0
    place_order(account, 9, 0, 0.5)
    assert account.order[0] == 0.5


def test_drop_limit_sells_everything_and_pauses():
    rules = Rules(cost=0.0, stop_loss=0.99)  # keep the stop loss out of the way
    account, fills = buy_one_coin(rules)
    assert close_candle(account, rules, 1, prices(100))
    assert not close_candle(account, rules, 2, prices(60))  # account is down 20%
    open_candle(account, rules, fills, 3, prices(61), prices(61))
    assert fills.reason[1] == Reason.DROP_LIMIT
    assert account.quantity[0] == 0
    assert not close_candle(account, rules, 182, prices(61))
    assert close_candle(account, rules, 183, prices(61))
    assert account.worst_drop[0] == pytest.approx(0.2)


def test_two_coins_share_the_same_cash():
    account, fills = new_account(2, FREE), new_fills(5)
    place_order(account, 0, 0, 0.5)
    place_order(account, 0, 1, 0.5)
    open_candle(account, FREE, fills, 1, prices(100, 10), prices(100, 10))
    assert account.cash[0] == 0
    assert list(account.quantity) == [50, 500]
