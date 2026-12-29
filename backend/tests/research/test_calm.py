import numpy as np

from research import calm


def test_a_bond_earns_its_interest_and_falls_when_rates_rise():
    assert np.isclose(calm.bond(0.06, 0.06), 1.03 ** (1 / 6) - 1, atol=1e-6)
    assert -0.08 < calm.bond(0.06, 0.07) < -0.06 and calm.bond(0.06, 0.05) > 0.07


def test_decisions_use_only_the_months_before():
    r = np.random.default_rng(1).normal(0.005, 0.03, (3, 100))
    part, stay = calm.weights(r, True)
    changed = r.copy()
    changed[:, 60:] = -0.2
    p, s = calm.weights(changed, True)
    assert np.allclose(part[:, :61], p[:, :61]) and (stay[:, :61] == s[:, :61]).all() and (s[:, 62] == 0).all()
    assert np.allclose(part[:, 40].sum(), 1) and (part[:, : calm.CALM] == 0).all()


def test_costs_fee_and_cash():
    results, cash = np.array([[0.1, 0.1], [0.0, 0.0]]), np.array([0.01, 0.01])
    got = calm.follow(results, cash, np.array([[0.5, 0.5], [0.0, 0.0]]), 0.01)
    first = 0.05 + 0.005 - 0.5 * calm.FEE / 12 - 0.5 * 0.01
    moved = abs(0.5 - 0.5 * 1.1 / (1 + first))
    assert np.allclose(got, [first, 0.05 + 0.005 - 0.5 * calm.FEE / 12 - moved * 0.01])


def test_month_ends():
    assert calm.month_ends(["2020-01-30", "2020-01-31", "2020-02-28", "2020-02-29"], [1, 2, 3, float("nan")]) == {202001: 2, 202002: 3}
