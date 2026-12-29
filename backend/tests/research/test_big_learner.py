import numpy as np
import pytest

from research import big_learner as b


@pytest.fixture(scope="module")
def market():
    """60 made-up coins, 600 days. The middle of the range of aggressive buying means that a coin rises the week after."""
    rng, shape = np.random.default_rng(4), (60, 600)
    bought = rng.uniform(0.3, 0.7, shape)
    seven = b.window(bought, 7, np.mean)
    good = np.nan_to_num(-np.abs(seven - 0.5) / np.nanstd(seven))
    change = rng.normal(0, 0.03, shape)
    change[:, 1:] += 0.02 * (good - good.mean(0))[:, :-1]
    close = 100 * np.exp(np.cumsum(change, axis=1))
    opens = np.concatenate([np.full((60, 1), 100.0), close[:, :-1]], axis=1)
    dollars = rng.uniform(3e6, 9e6, shape)
    return {"open": opens, "high": np.maximum(opens, close) * 1.01, "low": np.minimum(opens, close) * 0.99, "close": close,
            "dollars": dollars, "trades": rng.uniform(1e3, 2e3, shape), "bought": bought * dollars}


def votes(market, begin=350):
    use, gains = b.usable(market), b.earned(market)
    return b.learn(np.stack([b.ranks(v, use) for v in b.signals(market).values()], axis=-1), use, gains, begin), use, gains


def test_it_finds_a_pattern_and_nothing_without_one(market):
    found, use, gains = votes(market)
    days = np.arange(350, 590)
    assert b.skill(found, use, gains, days).mean() > 0.1
    rng = np.random.default_rng(1)
    mixed = np.array([rng.permutation(gains[:, d]) for d in range(gains.shape[1])]).T
    nothing = b.learn(np.stack([b.ranks(v, use) for v in b.signals(market).values()], axis=-1), use, mixed, 350)
    assert abs(b.skill(nothing, use, mixed, days).mean()) < 0.03


def test_there_are_22_signals(market):
    assert len(b.signals(market)) == 22


def test_the_future_never_changes_a_vote(market):
    today = 441  # the first day after learning again
    other = {k: v.copy() for k, v in market.items()}
    for v in other.values():
        v[:, today + 1 :] *= np.random.default_rng(9).uniform(0.2, 5, v[:, today + 1 :].shape)
    assert np.allclose(votes(market)[0][:, : today + 1], votes(other)[0][:, : today + 1])


def test_a_coin_that_dies_is_sold_at_its_last_price():
    prices = np.arange(1.0, 21.0)[None].repeat(3, 0)
    d = {"open": prices.copy(), "close": prices + 0.5}
    d["open"][1, 6:] = d["close"][1, 6:] = np.nan  # dead for good
    d["open"][2, 6:8] = d["close"][2, 6:8] = np.nan  # comes back as another coin
    d["open"][2, 8:] *= 1000
    gains = b.earned(d)
    assert gains[0, 2] == pytest.approx(11 / 4 - 1)
    assert gains[1, 2] == gains[2, 2] == pytest.approx(6.5 / 4 - 1)
    assert np.isnan(gains[1, 5]) and np.isnan(gains[0, 12:]).all()


def test_costs_are_paid_only_for_what_changes():
    use, gains, days = np.ones((40, 21), bool), np.zeros((40, 21)), np.arange(21)
    same = np.arange(40.0)[:, None].repeat(21, 1)
    assert b.trade(same, use, gains, days, 0.01)[-1] == pytest.approx(0.99 * 0.99)
    swapped = same.copy()
    swapped[:, 7:14] *= -1
    assert b.trade(swapped, use, gains, days, 0.01)[-1] == pytest.approx(0.99 * 0.98 * 0.98 * 0.99)


def test_blind_learners_are_not_skilled(market):
    use, gains = b.usable(market), b.earned(market)
    rng, days = np.random.default_rng(3), np.arange(100, 590)
    assert sum(b.skilled(b.skill(b.blind(use, rng), use, gains, days)) for _ in range(20)) == 0


@pytest.mark.parametrize("how", [np.mean, np.sum, np.var, np.std, np.max, np.min])
def test_the_fast_window_equals_numpy(how):
    values = np.random.default_rng(6).normal(size=(5, 80))
    values[1, 30] = values[2, 0] = np.nan
    simple = np.full(values.shape, np.nan)
    for t in range(6, 80):
        simple[:, t] = how(values[:, t - 6 : t + 1], axis=1)
    assert np.allclose(b.window(values, 7, how), simple, equal_nan=True, rtol=1e-12)
