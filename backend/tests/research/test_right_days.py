import asyncio

import numpy as np
from test_school_results import prices

from app.engine.rules import Rules
from research import ai_school as school
from research import right_days as d


def different_days() -> dict:
    """Six parts with prices of their own."""
    found = {}
    for part in range(6):
        history, start = prices()
        moves = np.random.default_rng(part).normal(0, 0.02, history.close.shape)
        close = 100 * np.exp(np.cumsum(moves, axis=1))
        opened = np.concatenate([close[:, :1], close[:, :-1]], axis=1)
        history = history._replace(open=opened, high=np.maximum(opened, close), low=np.minimum(opened, close), close=close)
        found |= {(part, pair): (history, start, school.market_of(history)) for pair in range(2)}
    return found


def test_who_sees_the_future_is_found_and_who_always_holds_is_not():
    days = different_days()
    assert d.rank(d.invented(np.random.default_rng(1), 1.0, days, 6), days)["as good on other days"] <= 0.05
    holds = {key: np.where(np.arange(len(h.time)) == start, 0.4, 0.0) * np.ones((2, 1)) for key, (h, start, _) in days.items()}
    assert d.rank(holds, days)["as good on other days"] > 0.05
    assert d.rank({key: o for key, o in holds.items() if key[0] < 4}, days) is None


def test_an_automatic_sale_is_copied_as_a_sale():
    history, start, _ = different_days()[0, 0]
    close = history.close.copy()
    close[:, start + 10:] *= 0.8  # falls far below what was paid
    opened = np.concatenate([close[:, :1], close[:, :-1]], axis=1)
    history = history._replace(open=opened, high=np.maximum(opened, close), low=np.minimum(opened, close), close=close)
    orders = np.zeros(close.shape)
    orders[0, start] = 0.4
    done = d.really_done(orders, history, start, school.market_of(history))
    assert done[0, start] == 0.4 and (done == -1).sum() == 1 and not done[1].any()
    assert d.result_of(orders, history, start, school.market_of(history)) != d.result_of(orders, history, start, school.market_of(history), Rules())


def test_reads_the_decisions_of_an_account():
    history, start = prices()
    account = asyncio.run(school.live({"rule": True, "daily": True}, history, start))
    again = d.result_of(d.orders_of(account, history), history, start, school.market_of(history), Rules())
    assert abs(again - (account["equity"][-1] / 10_000 - 1)) < 1e-6
