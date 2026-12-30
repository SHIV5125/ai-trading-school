from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

from app.api.choices import AHEAD, BEFORE, one_coin

AT, FOUR_HOURS = datetime(2026, 12, 1, tzinfo=timezone.utc), timedelta(hours=4)


def prices(after: int, step: float) -> dict:
    """Always 100 until the choice. Then the first candle opens at 100 and every candle ends `step` higher."""
    return {AT + n * FOUR_HOURS: (100.0 + max(0, n - 1) * step, 100.0 + max(0, n) * step) for n in range(-BEFORE, after + 1)}


def choice(action, percent=0):
    return SimpleNamespace(candle=AT, choices={"BTCUSDT": {"action": action, "percent": percent}})


def test_a_choice_is_judged_a_day_later_and_not_earlier():
    bought = one_coin(choice("buy", 30), "BTCUSDT", prices(AHEAD, 1.0), False)
    assert (bought["did"], round(bought["move"], 6), bought["right"], bought["at"]) == ("bought", 0.06, True, BEFORE)
    assert len(bought["path"]) == BEFORE + 1 + AHEAD and bought["path"][BEFORE] == 0 and bought["path"][-1] == 0.06
    assert one_coin(choice("sell"), "BTCUSDT", prices(AHEAD, 1.0), True)["right"] is False
    early = one_coin(choice("buy", 30), "BTCUSDT", prices(AHEAD - 1, 1.0), False)
    assert early["right"] is None and round(early["move"], 6) == 0.05


def test_a_buy_of_nothing_is_no_purchase_and_missing_prices_break_nothing():
    assert one_coin(choice("buy", 0), "BTCUSDT", prices(0, 1.0), False) | {"path": []} == {"did": "stayed in cash", "move": None, "right": None, "path": [], "at": BEFORE}
    assert one_coin(choice("wait"), "BTCUSDT", {}, True) == {"did": "kept", "move": None, "right": None, "path": [], "at": 0}
