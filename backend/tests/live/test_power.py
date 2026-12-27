"""The PC is kept awake while it is plugged in or the battery is well filled."""
import asyncio

from app.live import power
from app.live.power import Power


def run_with(monkeypatch, readings, percent=20):
    """Runs stay_awake through the given plugged-in readings and returns every request made to Windows."""
    asked, left = [], list(readings)

    def read():
        if not left:
            raise asyncio.CancelledError
        return Power(left.pop(0), percent)

    monkeypatch.setattr(power, "CHECK_SECONDS", 0)
    monkeypatch.setattr(power, "read_power", read)
    monkeypatch.setattr(power, "ask_to_stay_awake", lambda wanted: asked.append(wanted) or True)
    try:
        asyncio.run(power.stay_awake())
    except asyncio.CancelledError:
        pass
    return asked


def test_long_time_on_battery_lets_the_pc_sleep_until_plugged_in_again(monkeypatch):
    assert run_with(monkeypatch, [True] + [False] * power.LET_GO_AFTER + [True]) == [True, False, True, False]


def test_a_loose_charger_does_not_let_the_pc_sleep(monkeypatch):
    dropouts = ([True] + [False] * (power.LET_GO_AFTER - 1)) * 3
    assert run_with(monkeypatch, dropouts) == [True, False]  # asked once, and let go only at the end


def test_a_well_filled_battery_keeps_the_pc_awake(monkeypatch):
    long = [False] * (power.LET_GO_AFTER * 3)
    assert run_with(monkeypatch, long, power.ENOUGH) == [True, False]  # let go only at the end
    assert run_with(monkeypatch, long, power.ENOUGH - 1) == [False, False]
    assert run_with(monkeypatch, long, None) == [False, False]


def test_on_battery_the_pc_may_sleep(monkeypatch):
    assert run_with(monkeypatch, [False, False]) == [False, False]
