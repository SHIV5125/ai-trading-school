import numpy as np

from app.engine.rules import Rules
from app.traders.brain import STYLES, WEIGHTS
from app.traders.signals import build_signals
from app.training import evolution
from app.training.replay import Market

HOURS_4 = 4 * 3_600_000


def test_each_council_trades_only_candles_it_never_saw():
    times = np.arange(10) * HOURS_4
    assert evolution.spans([int(times[2]), int(times[6])], times) == [(3, 7), (7, 10)]
    assert evolution.spans([int(times[9])], times) == [(10, 10)]  # just trained: nothing to grade yet


def test_every_rule_must_hold():
    assert evolution.judge(200, 0.1, 40, 0.005)["passed"]
    for weak in ((100, 0.1, 40, 0.005), (200, -0.1, 40, 0.005), (200, 0.1, 10, 0.005), (200, 0.1, 40, 0.03)):
        found = evolution.judge(*weak)
        assert not found["passed"] and len(found["missing"]) == 1


def test_prices_before_and_during_training_do_not_change_the_grade(monkeypatch):
    monkeypatch.setattr(evolution, "RANDOM_TRADERS", 5)
    random = np.random.default_rng(3)
    close = 100 * np.exp(np.cumsum(random.normal(0, 0.01, (2, 1200)), axis=1))
    opens = np.concatenate([close[:, :1], close[:, :-1]], axis=1)
    high, low, times = np.maximum(opens, close) * 1.002, np.minimum(opens, close) * 0.998, np.arange(1200) * HOURS_4
    signals = build_signals(high, close, np.ones_like(close))
    style = next(iter(STYLES))
    council = {"name": "a", "trained_until": int(times[799]), "members": [{"style": style, "weights": random.normal(0, 0.7, WEIGHTS).tolist()}]}
    grade = lambda o, l, c: evolution.grade([council], Market(o, l, c, signals), times, Rules())
    honest = grade(opens, low, close)
    changed = [column.copy() for column in (opens, low, close)]
    for column in changed:
        column[:, :790] *= 3
    assert grade(*changed) == honest
    assert honest["months"][0]["days"] < 400 / 6 and not honest["passed"]


def test_twenty_coins_have_a_stricter_mark():
    assert evolution.judge(200, 0.1, 40, 0.008)["passed"]
    assert not evolution.judge(200, 0.1, 40, 0.008, evolution.MOST_LUCKY_TWENTY)["passed"]
    assert evolution.TWENTY_RULES.max_position == 0.1 and len(evolution.TWENTY) == 20


def test_a_new_school_has_nothing_to_show():
    empty = Market(*(np.zeros((2, 0)) for _ in range(3)), np.zeros((2, 0, 1)))
    record = evolution.grade([], empty, np.array([], dtype=np.int64), Rules())
    assert record["trades"] == 0 and not record["passed"]
