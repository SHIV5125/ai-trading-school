import numpy as np
import pytest

from research import all_coins, all_futures, both_sides as b


@pytest.fixture
def calm(monkeypatch):
    monkeypatch.setattr(b, "PICKS", 2)
    return np.ones((4, 14), bool), np.array([0.2, 0.1, -0.1, -0.2])[:, None].repeat(14, 1), np.zeros((4, 14)), np.arange(14)


def test_it_earns_from_both_sides(calm):
    use, gains, fees, days = calm
    assert b.trade(gains, use, gains, fees, days, 0)[-1] == pytest.approx(1.15**2)  # half of 15% from each side, twice
    assert b.trade(-gains, use, gains, fees, days, 0)[-1] == pytest.approx(0.85**2)


def test_a_market_that_falls_as_a_whole_does_not_matter(calm):
    use, gains, fees, days = calm
    assert b.trade(gains, use, gains - 0.3, fees, days, 0)[-1] == pytest.approx(1.15**2)


def test_buyers_pay_the_fee_and_the_other_side_receives_it(calm):
    use, gains, fees, days = calm
    fees[0] = fees[1] = 0.02
    assert b.trade(gains, use, gains, fees, days, 0)[-1] == pytest.approx(1.14**2)
    assert b.trade(-gains, use, gains, fees, days, 0)[-1] == pytest.approx(0.86**2)


def test_costs(calm):
    use, gains, fees, days = calm
    assert b.trade(gains, use, 0 * gains, fees, days, 0.01)[-1] == pytest.approx(0.99 * 0.99)
    turned = gains.copy()
    turned[:, 7:] *= -1
    assert b.trade(turned, use, 0 * gains, fees, days, 0.01)[-1] == pytest.approx(0.99 * 0.98 * 0.99)


def test_fees_of_the_seven_days_held():
    fees = np.arange(20.0)[None]
    assert b.fees_paid(fees)[0, 3] == sum(range(4, 11))
    midnight = 1_609_459_200_000  # 1 January 2021, 00:00
    first = midnight // 86_400_000 - all_futures.FIRST
    assert all_futures.fee_day(midnight + 5) == first - 1 and all_futures.fee_day(midnight + 8 * 3_600_000) == first


def test_years_months_and_drop():
    days = np.arange(21) + (np.datetime64("2021-12-20", "D").astype(int) - b.FIRST)
    money = np.array([1, 2, 1, 3.0])
    assert b.by_period(money, days, 4) == pytest.approx({"2021": 0.0, "2022": 2.0})
    assert b.worst_drop(money) == 0.5


def test_jup_is_a_coin_and_btcup_is_not():
    names = {"BTCUPUSDT", "BTCDOWNUSDT", "JUPUSDT", "SYRUPUSDT", "BULLUSDT", "BEARUSDT"}
    assert [n for n in sorted(names) if not all_coins.borrowed(n, names)] == ["JUPUSDT", "SYRUPUSDT"]
