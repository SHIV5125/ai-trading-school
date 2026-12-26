"""The timing score must reward good timing only: not hiding in cash, and not riding a rising market."""
import numpy as np

from app.engine.rules import Rules
from app.traders.brain import STYLES, WEIGHTS
from app.training.evolve import SchoolSettings, run_school
from app.training.lessons import PICKING_ENDS, Lessons
from app.training.replay import Market, replay
from app.training.scoring import timing, timing_table
from app.training.walk_forward import windows

FREE = Rules(cost=0.0)
MASK = STYLES["allround"].mask


def market(changes, signals=None):
    close = 100 * np.cumprod(1 + np.atleast_2d(changes), axis=1)
    opens = np.concatenate([close[:, :1], close[:, :-1]], axis=1)
    if signals is None:
        signals = np.zeros((*close.shape, 10))
    return Market(opens, np.minimum(opens, close), close, signals)


def brain(bias=0.0, first_signal=0.0):
    """Says the same thing always (bias), or follows the first signal."""
    weights = np.zeros(WEIGHTS)
    weights[-1], weights[0], weights[14 * 8] = bias, first_signal, 10.0 if first_signal else 0.0
    return weights


def edge(weights, prices, rules=FREE):
    return timing(weights[None], MASK[None], prices, rules, 0, prices.close.shape[1])


def test_hiding_in_cash_earns_nothing():
    assert edge(brain(bias=-5), market(np.full(300, 0.001))) == (0.0, 0.0, 0)


def test_riding_a_rising_market_is_not_skill():
    result, growth, _ = edge(brain(bias=5), market(np.full(600, 0.0005)))
    assert growth > 0.1
    assert abs(result) < 0.02


def test_being_in_at_the_right_moments_scores_and_the_wrong_moments_lose():
    changes = np.where(np.arange(600) // 20 % 2 == 0, 0.003, -0.003)
    signals = np.zeros((1, 600, 10))
    signals[0, :-1, 0] = np.sign(changes[1:])
    good, bad = (edge(brain(first_signal=s), market(changes, signals)) for s in (5.0, -5.0))
    assert good[2] > 5 and bad[2] > 5
    assert good[0] > 0.2 and bad[0] < -0.2


def test_growth_matches_the_normal_replay():
    random = np.random.default_rng(3)
    prices = market(random.normal(0, 0.02, (2, 1500)), random.normal(0, 1, (2, 1500, 10)))
    weights = random.normal(0, 0.7, WEIGHTS)
    account = replay(weights, MASK, prices, 0, 1500).account
    _, growth, trades = edge(weights, prices, Rules())
    assert trades == account.trades[0] > 0
    assert np.isclose(growth, np.log(account.equity[0] / Rules().start_cash), rtol=1e-12)


def test_a_school_can_learn_with_the_timing_score():
    random = np.random.default_rng(1)
    prices = market(random.normal(0, 0.02, (1, 3000)), random.normal(0, 1, (1, 3000, 10)))
    lessons = Lessons(prices, np.arange(3000), np.array([[0, 1500]]), np.array([[1500, 2200]]), np.array([[2200, 3000]]))
    settings = SchoolSettings(traders=20, generations=3, lessons=4, lesson_length=600, survivors=3)
    champion = run_school("allround", 1, lessons, settings, score="timing")
    table = timing_table(champion.weights[None], MASK, prices, lessons.picking, Rules())
    assert np.isclose(table.mean(), champion.picking_score)


def test_windows_join_up_and_stop_before_the_exam():
    spans = windows()
    assert all(earlier[2] == later[1] for earlier, later in zip(spans, spans[1:]))
    assert all(practice < picking < end for practice, picking, end in spans)
    assert spans[-1][2] == PICKING_ENDS
