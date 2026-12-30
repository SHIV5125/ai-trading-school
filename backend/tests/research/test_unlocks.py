import numpy as np
import pytest

from research import unlocks as u
from research.toolkit import FIRST


@pytest.fixture
def prices():
    """AAA falls 1% a day, BBB jumps to the double on day 50, Ethereum stands still."""
    days = u.DAYS
    level = np.ones((3, days))
    level[0] = 0.99 ** np.arange(days)
    level[1, 50:] = 2.0
    high = np.ones((3, days))
    high[1, 49] = 2.0
    trading = np.array([[2.0], [1.0], [3.0]]) * np.ones((3, days))
    return u.Prices(np.array(["AAAUSDT", "BBBUSDT", "ETHUSDT"]), level, high, np.zeros((3, days)), np.ones((3, days), bool), trading)


def test_a_falling_coin_pays_and_a_jump_costs_the_security(prices, monkeypatch):
    monkeypatch.setattr(u, "BASKET", 1)  # only the most traded coin, Ethereum, which stands still
    bets = np.array([[0, 100], [1, 60]])
    assert u.earned(prices, bets) == pytest.approx([1 - 0.99**30 - 0.006, -0.9 - 0.006])
    prices.fees[0, 70:100] = 0.001  # buyers of the coin pay, so the bet against it gets it
    prices.fees[2, 70:100] = 0.0005  # and the Ethereum that was bought pays
    assert u.earned(prices, bets)[0] == pytest.approx(1 - 0.99**30 - 0.006 + 0.001 * (0.99 ** np.arange(30)).sum() - 0.015)
    prices.fees[:, 100:] = 9.0  # after the end nothing counts
    assert u.earned(prices, bets)[0] < 1


def test_only_large_unlocks_from_a_calendar_count_and_bets_never_overlap(prices):
    def project(symbol, *unlocks, recipient="Team"):
        return {"tokenPrice": [{"symbol": symbol}], "maxSupply": 1000, "unlockEvents": [{"timestamp": (FIRST + day) * 86_400 + 5, "cliffAllocations": [{"recipient": recipient, "amount": amount}]} for day, amount in unlocks]}

    prices.names[2] = "LINKUSDT"
    found = u.events(prices, [project("aaa", (10, 50), (100, 10), (110, 50), (131, 9), (140, 20)), project("LINK", (200, 500)), project("CCC", (200, 500))])
    assert found.tolist() == [[0, 100], [0, 140]]  # day 10 is too early, 110 overlaps, 131 is too small
    prices.may[0, 70] = False
    assert u.events(prices, [project("AAA", (100, 10))]).tolist() == []


def test_bets_of_one_month_count_as_one():
    values, alone, together = np.array([0.1, 0.3, 0.1, 0.3]), np.arange(4), np.array([0, 0, 1, 1])
    assert u.t_by_month(values, alone) == pytest.approx(values.mean() / values.std(ddof=1) * 2)
    assert u.t_by_month(np.array([0.1, 0.1, 0.3, 0.3]), together) < u.t_by_month(np.array([0.1, 0.1, 0.3, 0.3]), alone)


def test_the_basket_holds_the_most_traded_coins_but_never_the_coin_itself(prices, monkeypatch):
    days = np.arange(70, 100)
    monkeypatch.setattr(u, "BASKET", 2)
    assert u.basket(prices, 2, days, 100) == pytest.approx((0.99**30 - 1) / 2)  # AAA and BBB
    monkeypatch.setattr(u, "BASKET", 1)
    assert u.basket(prices, 2, days, 100) == pytest.approx(0.99**30 - 1) and u.basket(prices, 0, days, 100) == 0
    prices.open[0, 80:] = np.nan  # it vanishes and stays at its last price
    assert u.basket(prices, 2, days, 100) == pytest.approx(0.99**9 - 1)
