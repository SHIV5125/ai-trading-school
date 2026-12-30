from math import sqrt

import numpy as np
import pytest

from research import coin_insurance as c


def test_prices_and_volatility_fit_each_other():
    assert c.value(100, 100, 0.2, True) == pytest.approx(7.966, abs=0.001) and c.value(100, 100, 0.2, False) == pytest.approx(7.966, abs=0.001)
    assert c.value(100, 90, 0.2, True) - c.value(100, 90, 0.2, False) == pytest.approx(10)
    for call in (True, False):
        assert c.volatility(c.value(100, 95, 0.7 * sqrt(0.08), call), 100, 95, 0.08, call) == pytest.approx(0.7)
    assert np.isnan(c.volatility(0.0001, 100, 60, 0.08, True))


def test_the_last_friday():
    assert [str(np.datetime64(c.last_friday(m), "s")) for m in ("2021-06", "2024-02", "2023-09")] == ["2021-06-25T08:00:00", "2024-02-23T08:00:00", "2023-09-29T08:00:00"]


def test_selling_earns_nothing_when_the_price_moves_as_expected_and_the_premium_when_it_stands_still(monkeypatch):
    monkeypatch.setattr(c, "HEDGE", 0.0), monkeypatch.setattr(c, "FEE", 0.0), monkeypatch.setattr(c, "AT_THE_END", 0.0)
    left = [(27 - n) / 365 for n in range(27)]
    profit, premium = c.bet([100.0] * 28, left, 0.7)
    assert profit == pytest.approx(premium)
    luck, results = np.random.default_rng(1), []
    for real in (0.7, 0.5, 0.9):
        steps = luck.normal(0, real / sqrt(365), (3000, 27))
        paths = 100 * np.exp(np.concatenate([np.zeros((3000, 1)), (steps - real**2 / 730).cumsum(1)], 1))
        results.append(np.mean([c.bet(p.tolist(), left, 0.7)[0] for p in paths]) / premium)
    assert abs(results[0]) < 0.02 and results[1] == pytest.approx(2 / 7, abs=0.03) and results[2] == pytest.approx(-2 / 7, abs=0.03)


def test_costs_only_cost():
    left = [(27 - n) / 365 for n in range(27)]
    path = (100 * np.exp(np.random.default_rng(2).normal(0, 0.03, 28).cumsum())).tolist()
    free, usual, double = (c.bet(path, left, 0.7, n)[0] for n in (0.0, 1.0, 2.0))
    assert free > usual > double and usual - double == pytest.approx(free - usual, rel=1e-6)


def test_only_what_sellers_got_for_the_right_options_counts():
    known = {int(np.datetime64("2021-06-01", "s").astype(int)) + 4 * c.HOUR * n: 40_000.0 for n in range(8)}
    years = (c.last_friday("2021-06") - int(np.datetime64("2021-06-01T02:00", "s").astype(int))) / c.YEAR

    def trade(name, moves, side="sell"):
        _, _, strike, kind = name.split("-")
        return {"symbol": name, "side": side, "timestamp": str(int(np.datetime64("2021-06-01T02:00", "s").astype(int)) * 10**6), "price": str(c.value(40_000, float(strike), moves * sqrt(years), kind == "C") / 40_000)}

    good = [trade(f"BTC-25JUN21-{k}-{kind}", m) for k, kind, m in ((41000, "C", 0.9), (42000, "C", 0.9), (39000, "P", 0.7), (38000, "P", 0.7))]
    others = [trade("BTC-25JUN21-40000-C", 2.0, "buy"), trade("BTC-4JUN21-40000-C", 2.0), trade("BTC-25JUN21-60000-C", 2.0), trade("ETH-25JUN21-40000-C", 2.0)]
    assert c.sold_at("2021-06", "BTC", known, good + others) == pytest.approx(0.8)
    assert np.isnan(c.sold_at("2021-06", "BTC", known, good[:3]))
