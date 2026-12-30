import numpy as np
import pytest

from research import young_coins as y


def world(young=12, old=25, weeks=6, seed=1):
    luck, n, t = np.random.default_rng(seed), young + old, weeks * 7 + 1
    return {"names": np.array([f"C{i}" for i in range(n)]), "age": np.r_[np.full(young, 100), np.full(old, 900)][:, None] + np.zeros((1, t), int), "can": np.ones((n, t), bool),
            "old": np.r_[np.zeros(young, bool), np.ones(old, bool)][:, None] & np.ones((1, t), bool), "month": np.arange(n)[:, None] * np.ones((1, t)), "gains": luck.normal(0, 0.1, (n, t)), "fees": luck.normal(0, 0.002, (n, t))}


def test_it_bets_against_the_young_and_buys_the_most_traded_old_ones():
    down, up = y.wanted(world(), 0, y.YOUNG)
    assert down[:12] == pytest.approx(0.5 / 12) and not down[12:].any()
    assert up[-20:] == pytest.approx(0.5 / 20) and not up[:-20].any()
    down, up = y.wanted(world(young=6), 0, y.YOUNG)
    assert down[:6] == pytest.approx(0.05) and up.sum() == pytest.approx(0.3)
    assert not y.wanted(world(young=4), 0, y.YOUNG)[0].any()


def test_the_account_equals_a_slow_simple_one():
    w, days = world(), np.arange(42)
    total = 0
    for part in range(7):
        cash, held = 1.0, {}
        for d in days[part::7]:
            down, up = y.wanted(w, d, y.YOUNG)
            target = {i: (up[i] - down[i]) * cash for i in range(37)}
            paid = 0.0015 * sum(abs(target[i] - held.get(i, 0)) for i in target)
            scale = (cash - paid) / cash  # sizes follow the money left after costs
            cash -= paid
            held = {}
            for i, size in target.items():
                cash += size * scale * (w["gains"][i, d] - w["fees"][i, d])
                held[i] = size * scale * (1 + w["gains"][i, d])
        total += cash - 0.0015 * sum(map(abs, held.values()))
    assert y.trade(w, days)[0][-1] == pytest.approx(total / 7, rel=1e-9)


def test_falling_young_coins_earn_and_blind_traders_do_not_touch_them():
    w = world()
    w["gains"][:], w["fees"][:] = 0, 0
    w["gains"][:12] = -0.05
    money, per_coin = y.trade(w, np.arange(42), cost=0.0)
    assert money[-1] == pytest.approx(1.025**6) and per_coin[:12] == pytest.approx(6 * 0.05 * 0.5 / 12)
    luck = np.random.default_rng(1).random(37)
    assert y.trade(w, np.arange(42), cost=0.0, luck=luck)[0][-1] == pytest.approx(1)
