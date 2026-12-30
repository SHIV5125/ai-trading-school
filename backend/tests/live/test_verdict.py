from datetime import datetime, timedelta, timezone

import numpy as np
import pytest

from app.database.tables import LiveCandle, LiveTrader
from app.live.verdict import ENOUGH_CANDLES, judge, verdicts
from app.market_data.ingest import save

random = np.random.default_rng(0)
YEAR = 2190


def market(size=YEAR):
    return random.standard_t(4, size) * 0.007  # fat tails, like real prices


def test_unskilled_traders_are_almost_never_called_skilled():
    found = []
    for _ in range(1000):
        m = market()
        holding = np.repeat(random.random(YEAR // 10) < 0.5, 10)  # in and out of the market at random
        found.append(judge(holding * m, m)["verdict"])
    assert (found.count("skill") + found.count("harmful")) / len(found) < 0.01


def test_riding_a_rising_market_is_not_skill():
    m = market() + 0.002
    assert judge(0.5 * m, m)["verdict"] == "cannot_tell"


def test_real_skill_and_real_harm_are_found():
    m = market()
    noise = random.normal(0, 0.003, YEAR)
    assert judge(0.5 * m + noise + 0.0005, m)["verdict"] == "skill"
    assert judge(0.5 * m + noise - 0.0005, m)["verdict"] == "harmful"


def test_short_records_and_unused_accounts_get_no_opinion():
    m = market(ENOUGH_CANDLES)
    assert judge(m[:-1] * 2, m[:-1]) == {"verdict": "too_early", "days": 29, "days_needed": 30}
    assert judge(np.zeros(ENOUGH_CANDLES), m)["verdict"] == "never_traded"


def test_verdicts_use_stored_accounts(empty_database):
    assert verdicts() == {"traders": {}, "news": None, "learning": None}
    first, count = datetime(2026, 1, 1, tzinfo=timezone.utc), ENOUGH_CANDLES
    moves = market(count)
    for symbol in ("BTCUSDT", "ETHUSDT"):
        save([{"symbol": symbol, "interval": "4h", "open_time": first + timedelta(hours=4 * i), "open": "100", "high": "200", "low": "1",
               "close": f"{100 * (1 + m):.8f}", "volume": "1"} for i, m in enumerate(moves)])
    with empty_database.begin() as db:
        for id, kind in ((1, {"reads_news": True}), (2, {"reads_news": False}), (3, {"reads_news": False, "learns": True}), (4, {"reads_news": True, "careful": True})):
            db.add(LiveTrader(id=id, name=str(id), analyst={"model": "m", **kind}, first_candle=first))
        db.flush()
        for id, edge in ((1, 0.002), (2, 0.0), (3, -0.002)):  # the learner must not be mixed up with the plain one
            equity = 10_000 * np.cumprod(1 + 0.5 * moves + edge + random.normal(0, 0.001, count))
            db.add_all(LiveCandle(trader_id=id, candle=first + timedelta(hours=4 * i), equity=float(e), cash=0.0, positions={}, orders={}) for i, e in enumerate(equity))
    result = verdicts()
    assert result["traders"][1]["verdict"] == result["news"]["verdict"] == "skill"
    assert result["traders"][1]["extra_per_year"] == pytest.approx(0.002 * YEAR, rel=0.2)
    assert result["traders"][2]["verdict"] == "cannot_tell"
    assert result["learning"]["verdict"] == "harmful"
