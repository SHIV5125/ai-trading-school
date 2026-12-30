import numpy as np
import pytest

from research import dilution as d


def test_growth_is_known_two_days_late_and_a_single_wrong_day_does_not_count():
    count = np.full((1, 200), 100.0)
    count[0, 150:] = 120.0  # 20 more coins on day 150
    count[0, 130] = 900.0  # one wrong day
    grew = d.growth(count)[0]
    assert np.isnan(grew[:96]).all() and grew[96:154] == pytest.approx(0)
    assert np.flatnonzero(grew > 0.1)[0] == 154  # on day 154 the days 148 to 152 are known, three of them with the new number
    assert np.isnan(d.growth(np.where(np.arange(200) == 150, np.nan, count))[0, 152:157]).all()


def test_a_coin_belongs_to_a_future_only_when_the_prices_agree(tmp_path, monkeypatch):
    price = np.linspace(1, 2, 50)
    np.savez(tmp_path / "s.npz", assets=np.array(["ace_other", "ace", "pepe"]), value=np.array([price * 3, price * 70, price * 9]), price=np.array([price * 5, price, price]))
    monkeypatch.setattr(d, "FILE", tmp_path / "s.npz")
    count = d.supply(np.array(["ACEUSDT", "1000PEPEUSDT", "NOTUSDT"]), np.array([price, price * 1000, price]))
    assert count[0] == pytest.approx(70) and count[1] == pytest.approx(9) and np.isnan(count[2]).all()


def world(coins=40, days=70):
    luck = np.random.default_rng(3)
    grew = np.where(np.arange(coins)[:, None] < 12, 0.3, 0.0) * np.ones((coins, days))
    return {"names": np.array([f"C{k}" for k in range(coins)]), "days": np.arange(days), "grew": grew, "can": luck.random((coins, days)) < 0.9, "age": np.full((coins, days), 400),
            "change": luck.normal(0, 0.1, (coins, days)), "fees": luck.normal(0, 0.003, (coins, days))}


def test_the_account_equals_a_simple_one():
    w = world()
    down, up = d.wanted(w)
    assert down.sum(0) == pytest.approx(up.sum(0)) and down.sum(0).max() == pytest.approx(0.5) and down.max() <= 0.05 and not (down > 0)[12:].any() and not (up > 0)[:12].any()
    money, per_coin = d.trade(w, down, up)
    parts = []
    for part in range(7):
        cash, coins = 1.0, np.zeros(40)  # worth of every position in money, bets against are negative
        for t in range(part, 70, 7):
            want = (up - down)[:, t] * cash
            cash_after = cash - 0.0015 * np.abs(want - coins).sum()
            scale = cash_after / cash  # positions are taken with the money that is left
            gain = (want * scale * (w["change"][:, t] - w["fees"][:, t])).sum()
            coins, cash = want * scale * (1 + w["change"][:, t]), cash_after + gain
        parts.append(cash - 0.0015 * np.abs(coins).sum())
    assert money[-1] == pytest.approx(np.mean(parts), rel=1e-9)
    assert per_coin.sum() == pytest.approx(((up - down) * (w["change"] - w["fees"])).sum() / 7)


def test_blind_choosers_bet_on_equally_many_coins_and_too_few_means_no_trade():
    w = world()
    a, b = d.wanted(w), d.wanted(w, np.random.default_rng(1).random(40))
    assert ((a[0] > 0).sum(0) == (b[0] > 0).sum(0)).all() and ((a[1] > 0).sum(0) == (b[1] > 0).sum(0)).all() and not ((b[0] > 0) & (b[1] > 0)).any()
    w["grew"][4:12] = 0.05
    assert all(not side.any() for side in d.wanted(w))


def test_blind_choosers_of_the_same_age_take_equally_many_young_coins():
    w = world()
    w["age"][::3] = 100
    a, b, young = d.wanted(w), d.wanted(w, np.random.default_rng(1).random(40), same_age=True), w["age"] <= 365
    for mine, theirs in zip(a, b):
        assert ((mine > 0) & young).sum(0).tolist() == ((theirs > 0) & young).sum(0).tolist() and (mine > 0).sum(0).tolist() == (theirs > 0).sum(0).tolist()
    assert not ((b[0] > 0) & (b[1] > 0)).any()


def test_overlapping_parts_do_not_flatter_the_sharpe_ratio():
    luck, honest, smooth = np.random.default_rng(2), [], []
    for _ in range(60):
        daily = luck.normal(0.001, 0.01, 7 * 210)
        money = np.mean([np.r_[1, np.cumprod(1 + daily[part : 7 * 200 + part].reshape(-1, 7).sum(1))] for part in range(7)], axis=0)
        honest.append(daily.mean() / daily.std() * 365**0.5)
        smooth.append(d.sharpe(money))
    assert np.mean(smooth) == pytest.approx(np.mean(honest), rel=0.06)
