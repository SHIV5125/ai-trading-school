import numpy as np
import pytest

from research import all_fees as f

T = 60


def world(coins=2, fee=0.001):
    flat = np.ones((coins, T))
    return f.Prices(np.array([f"C{i}" for i in range(coins)]), flat * 10, flat * 10, flat * 10, flat * 20, flat * 20, flat * fee, flat * 1e8)


def run(p, **more):
    return f.trade(p, *f.signal(p), 35, 50, **more)


def test_a_steady_fee_is_collected_after_costs():
    size = 1 / f.MOST / f.MONEY
    end = 1 + size * (15 * 0.001 - 4 * f.COST)
    second = (1 - 2 * f.COST * size) / f.MOST / f.MONEY
    assert run(world(1))["path"][-1] == pytest.approx(end)
    assert run(world(2))["path"][-1] == pytest.approx(end + second * (15 * 0.001 - 4 * f.COST))
    assert run(world(1, fee=0.0002))["starts"] == 0  # 7% a year is not enough to start


def test_the_price_does_not_matter_but_a_gap_between_coin_and_futures_does():
    p = world(1)
    p.spot[0, 40:] = p.high[0, 40:] = p.last[0, 40:] = 11
    p.future[0, 40:] = p.future_last[0, 40:] = 22
    even = run(p)["path"][-1]
    assert even == pytest.approx(run(world(1))["path"][-1], abs=1e-4)
    p.future[0, 41:] = 24.2
    assert run(p)["path"][-1] < even - 0.09 / 40


def test_a_jump_takes_the_security_and_sells_the_coin():
    p = world(1)
    p.high[0, 40] = 19
    r = run(p)
    size = 1 / f.MOST / f.MONEY
    assert r["forced"] == 1 and r["starts"] == 2
    assert r["path"][6] == pytest.approx(1 + size * (5 * 0.001 - 2 * f.COST - 1 - 2 * f.COST), abs=1e-5)


def test_an_ended_contract_is_closed_at_its_last_price():
    p = world(1)
    p.future[0, 45:] = p.fee[0, 45:] = np.nan
    r = run(p)
    assert r["starts"] == 1 and r["path"][-1] == pytest.approx(1 + (10 * 0.001 - 4 * f.COST) / 40)


def test_signals_only_know_the_past():
    p = world(3)
    luck = np.random.default_rng(1)
    p.fee[:] = luck.normal(0.0005, 0.001, p.fee.shape)
    usual, may = f.signal(p)
    q = world(3)
    q.fee[:] = p.fee
    q.fee[:, 45:], q.dollars[:, 45:] = 9, 0
    later, may_later = f.signal(q)
    assert np.allclose(usual[:, :46], later[:, :46], equal_nan=True) and (may[:, :46] == may_later[:, :46]).all()
    assert usual[1, 40] == pytest.approx(p.fee[1, 10:40].mean() * 365)
    assert np.allclose(f.signal(p, 1)[0][:, 32:], usual[:, 31:-1])


def test_months_that_come_in_waves_count_for_less():
    luck = np.random.default_rng(2)
    alone = luck.normal(0.3, 1, 200)
    waves = np.repeat(luck.normal(0.3, 1, 40), 5)
    plain = lambda x: x.mean() / x.std(ddof=1) * len(x) ** 0.5
    assert f.strength(alone) == pytest.approx(plain(alone), rel=0.35) and f.strength(waves) < 0.7 * plain(waves)
