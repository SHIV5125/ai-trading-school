import json

import numpy as np

from app.analyst import experience as e
from app.market_data.history import History

FOUR_HOURS = 14_400_000


def history(close, end):
    close = np.atleast_2d(close)
    return History(end - FOUR_HOURS * np.arange(close.shape[1])[::-1], close, close, close, close, close)


def test_situations_are_named_by_trend_and_by_the_last_week():
    luck = np.random.default_rng(1).normal(0, 0.005, 400)
    path = lambda week: 100 * np.exp(np.cumsum(np.where(np.arange(400) >= 358, week, 0) + luck - luck.mean()))
    assert e.situation(path(0.005)).endswith("clear rise") and e.situation(path(0.005)).startswith("above")
    assert e.situation(path(-0.005)).endswith("clear fall") and e.situation(path(-0.005)).startswith("below")


def test_nothing_after_the_last_day_is_counted():
    end = int(e.UNTIL.timestamp() * 1000) + 99 * FOUR_HOURS
    close = 100 * np.exp(np.cumsum(np.random.default_rng(2).normal(0, 0.01, (2, 900)), axis=1))
    later = close.copy()
    later[:, -100:] *= 3  # the first of these closes after UNTIL
    first, second = e.count(history(close, end)), e.count(history(later, end))
    assert first == second and first["all"]["weeks"] > 20 and sum(v["weeks"] for k, v in first.items() if k != "all") - first["all"]["weeks"] in range(-3, 4)
    assert e.count(history(np.delete(close, 500, axis=1), end)) != first


def test_the_kept_table_knows_every_situation():
    table = json.loads(e.FILE.read_text(encoding="utf-8"))
    assert len(table) == 7 and all(0.3 < v["higher"] < 0.75 and v["weeks"] > 20 for v in table.values())
    text = e.describe_experience(history(100 * np.exp(np.cumsum(np.random.default_rng(3).normal(0, 0.01, (2, 300)), axis=1)), 0), {"BTCUSDT": 100.0, "ETHUSDT": 100.0})
    assert text.count("weeks began like that") == 2 and "Any week" in text
