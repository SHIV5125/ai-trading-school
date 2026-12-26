import numpy as np

from app.engine.rules import Rules
from app.traders.brain import STYLES, WEIGHTS
from app.traders.signals import WARMUP, build_signals
from app.training.evolve import SchoolSettings, fitness, next_generation, run_school, score_table
from app.training.lessons import DAY, Lessons, random_lessons, split_at_breaks
from app.training.replay import Market, replay

FOUR_HOURS = DAY // 6


def one_coin_market(candles=3000):
    random = np.random.default_rng(4)
    close = 100 * np.exp(np.cumsum(random.normal(0.0005, 0.02, (1, candles)), axis=1))
    opens = np.concatenate([close[:, :1], close[:, :-1]], axis=1)
    high, low = np.maximum(opens, close) * 1.01, np.minimum(opens, close) * 0.99
    return Market(opens, low, close, build_signals(high, close, np.ones_like(close)))


def test_parallel_scores_match_the_normal_replay():
    market, mask = one_coin_market(), STYLES["trend"].mask
    brains = np.random.default_rng(5).normal(0, 0.7, (6, WEIGHTS))
    table = score_table(brains, mask, market, np.array([[WARMUP, 1500], [1500, 3000]]), Rules())
    account = replay(brains[3], mask, market, 1500, 3000).account
    expected = np.log(account.equity[0] / 10_000) - account.worst_drop[0] - (0.3 if account.trades[0] < 2 else 0)
    assert np.isclose(table[3, 1], expected, rtol=1e-12)


def test_council_of_identical_brains_trades_like_one():
    market, mask = one_coin_market(), STYLES["allround"].mask
    brain = np.random.default_rng(6).normal(0, 0.7, WEIGHTS)
    alone = replay(brain, mask, market, WARMUP, 3000)
    council = replay(np.stack([brain] * 4), np.stack([mask] * 4), market, WARMUP, 3000)
    assert alone.account.trades[0] > 0
    assert np.isclose(alone.account.equity[0], council.account.equity[0], rtol=1e-12)


def test_one_terrible_lesson_is_not_hidden_by_the_average():
    steady, reckless = [0.1] * 8, [0.4] * 7 + [-2.0]
    scores = fitness(np.array([steady, reckless]))
    assert np.isclose(np.mean(steady), np.mean(reckless))
    assert scores[0] > scores[1]


def test_best_traders_survive_unchanged():
    ranked = np.random.default_rng(7).normal(size=(20, WEIGHTS))
    settings = SchoolSettings(traders=20, survivors=3)
    children = next_generation(ranked, settings, 0.3, np.random.default_rng(8))
    assert children.shape == ranked.shape
    np.testing.assert_array_equal(children[:3], ranked[:3])
    assert not np.array_equal(children[3:], ranked[3:])


def test_history_is_cut_at_long_gaps_and_token_swaps():
    time = np.arange(10) * FOUR_HOURS
    time[4:] += 8 * DAY
    opens = np.array([1, 1, 1, 1, 1, 1, 1, 1000, 1000, 1000.0])
    assert split_at_breaks(time, opens, opens) == [(0, 4), (4, 7), (7, 10)]


def test_lessons_never_leave_their_period():
    periods = np.array([[100, 700], [5000, 9000]])
    for start, end in random_lessons(periods, 500, 2000, np.random.default_rng(9)):
        assert any(a <= start < end <= b for a, b in periods)


def test_same_seed_gives_the_same_champion():
    market = one_coin_market()
    lessons = Lessons(market, np.arange(3000), np.array([[200, 1500]]), np.array([[1500, 2200]]), np.array([[2200, 3000]]))
    settings = SchoolSettings(traders=20, generations=4, lessons=4, lesson_length=600, survivors=3, check_every=2)
    first, second = (run_school("trend", 1, lessons, settings) for _ in range(2))
    np.testing.assert_array_equal(first.weights, second.weights)
