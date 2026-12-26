from datetime import datetime, timezone
from types import SimpleNamespace

import pytest

from app.live.hire import forming_candle
from app.live.paper_trader import RecordChanged, check_unchanged

NOON = datetime(2026, 1, 1, 12, tzinfo=timezone.utc)
FILL = {"candle": NOON, "symbol": "BTCUSDT", "reason": "trader_buy", "price": 100.0, "quantity": 2.0}


def test_new_traders_start_on_the_unfinished_candle():
    assert forming_candle(datetime(2026, 1, 1, 15, 59, 59, tzinfo=timezone.utc)) == NOON
    assert forming_candle(NOON) == NOON


def test_matching_record_is_accepted():
    check_unchanged("t", SimpleNamespace(equity=10_000.0), [SimpleNamespace(**FILL)], {"equity": 10_000.0}, [FILL])


@pytest.mark.parametrize("change", [{"price": 100.01}, {"quantity": 1.0}, {"reason": "stop_loss"}, {"symbol": "ETHUSDT"}])
def test_changed_trade_is_refused(change):
    stored = SimpleNamespace(**{**FILL, **change})
    with pytest.raises(RecordChanged):
        check_unchanged("t", SimpleNamespace(equity=10_000.0), [stored], {"equity": 10_000.0}, [FILL])


def test_changed_balance_or_missing_trade_is_refused():
    with pytest.raises(RecordChanged):
        check_unchanged("t", SimpleNamespace(equity=10_001.0), [], {"equity": 10_000.0}, [])
    with pytest.raises(RecordChanged):
        check_unchanged("t", None, [SimpleNamespace(**FILL)], {"equity": 10_000.0}, [])
