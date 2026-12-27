"""Evolution: traders compete on random lessons, the best survive and have slightly changed children."""
from typing import Callable, NamedTuple

import numpy as np
from numba import njit, prange

from app.engine.rules import Rules
from app.traders.brain import STYLES, WEIGHTS
from app.training.fast import race
from app.training.lessons import Lessons, random_lessons
from app.training.scoring import timing_table


class SchoolSettings(NamedTuple):
    traders: int = 200
    generations: int = 60
    lessons: int = 48  # new random lessons each generation, the same for every trader
    lesson_length: int = 2000  # candles, about 11 months
    survivors: int = 10
    check_every: int = 3  # generations between tests on the picking period
    candidates: int = 5  # best traders tested each time


class Champion(NamedTuple):
    weights: np.ndarray
    generation: int
    picking_score: float


@njit(cache=True, parallel=True)
def score_table(brains, mask, market, lessons, rules):
    """Score of every brain on every lesson: growth, minus the worst drop, minus 0.3 for not trading."""
    scores = np.zeros((len(brains), len(lessons)))
    for b in prange(len(brains)):
        for n in range(len(lessons)):
            growth, worst_drop, trades, _ = race(brains[b], mask, market.open[0], market.low[0], market.close[0],
                                                 market.signals[0], rules, lessons[n, 0], lessons[n, 1])
            scores[b, n] = growth - worst_drop - (0.3 if trades < 2 else 0.0)
    return scores


# safe: growth minus the worst drop, which staying in cash nearly wins. timing: only what good timing added.
SCORES = {"safe": score_table, "timing": timing_table}


def fitness(scores: np.ndarray) -> np.ndarray:
    """Half the average score, half the average of the worst quarter, so mistakes cannot hide behind luck."""
    worst = np.sort(scores, axis=1)[:, : max(1, scores.shape[1] // 4)]
    return (scores.mean(axis=1) + worst.mean(axis=1)) / 2


def next_generation(ranked: np.ndarray, settings: SchoolSettings, change: float, random: np.random.Generator) -> np.ndarray:
    """ranked holds brains from best to worst. The best survive unchanged; the rest are replaced by children."""
    children = settings.traders - settings.survivors
    # Each parent is the best of 3 random traders. A lower index is a better trader.
    parents = random.integers(0, len(ranked), (2, children, 3)).min(axis=2)
    mixed = np.where(random.random((children, WEIGHTS)) < 0.5, ranked[parents[0]], ranked[parents[1]])
    mutated = random.random((children, WEIGHTS)) < 0.15
    return np.concatenate([ranked[: settings.survivors], mixed + mutated * random.normal(0, change, mixed.shape)])


def run_school(style: str, seed: int, lessons: Lessons, settings: SchoolSettings = SchoolSettings(),
               report: Callable[[int, float, float], None] = lambda *_: None, rules: Rules = Rules(),
               score: str = "safe", watch: Callable[[int, np.ndarray, float | None], None] = lambda *_: None) -> Champion:
    """Train one style. The champion is whoever did best on the picking period, never on the exam.

    watch sees every generation: each trader's average score, and on test generations the best one's score on unseen prices.
    """
    random, mask, table = np.random.default_rng(seed), STYLES[style].mask, SCORES[score]
    brains, champion = random.normal(0, 0.7, (settings.traders, WEIGHTS)), None
    for generation in range(1, settings.generations + 1):
        today = random_lessons(lessons.practice, settings.lessons, settings.lesson_length, random)
        practised = table(brains, mask, lessons.market, today, rules)
        result, unseen = fitness(practised), None
        order = np.argsort(-result)
        brains = brains[order]
        if generation % settings.check_every == 0 or generation == settings.generations:
            best = brains[: settings.candidates]
            picked = table(best, mask, lessons.market, lessons.picking, rules)
            tested, unseen = fitness(picked), float(picked[0].mean())
            top = int(tested.argmax())
            if champion is None or tested[top] > champion.picking_score:
                champion = Champion(best[top].copy(), generation, float(tested[top]))
            report(generation, float(result[order[0]]), float(tested[top]))
        watch(generation, practised.mean(axis=1)[order], unseen)
        change = 0.5 * (1 - generation / settings.generations) + 0.1
        brains = next_generation(brains, settings, change, random)
    return champion
