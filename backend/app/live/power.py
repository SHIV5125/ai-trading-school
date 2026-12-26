"""Is this PC plugged in? A laptop on battery can sleep or run out, and then live decisions are missed."""
import asyncio
import ctypes
import logging
import sys
from typing import NamedTuple

log = logging.getLogger("power")
CHECK_SECONDS = 30
LET_GO_AFTER = 10  # checks in a row on battery, so 5 minutes


class Power(NamedTuple):
    plugged_in: bool
    percent: int | None  # None when there is no battery or Windows does not know


class _Status(ctypes.Structure):  # SYSTEM_POWER_STATUS
    _fields_ = [("ac_line", ctypes.c_ubyte), ("battery_flag", ctypes.c_ubyte), ("percent", ctypes.c_ubyte),
                ("saver", ctypes.c_ubyte), ("seconds_left", ctypes.c_ulong), ("seconds_full", ctypes.c_ulong)]


def read_power() -> Power:
    """Assumes plugged in when the answer is unknown, so a desktop PC never shows a warning."""
    status = _Status()
    if sys.platform != "win32" or not ctypes.windll.kernel32.GetSystemPowerStatus(ctypes.byref(status)):
        return Power(True, None)
    return Power(status.ac_line != 0, status.percent if status.percent <= 100 else None)


CONTINUOUS, SYSTEM_REQUIRED = 0x80000000, 0x00000001


def ask_to_stay_awake(wanted: bool) -> bool:
    """Asks Windows not to sleep when idle. The screen may still turn off, and closing the lid still sleeps.

    Changes no setting: Windows drops the request when the calling thread ends.
    """
    if sys.platform != "win32":
        return False
    return ctypes.windll.kernel32.SetThreadExecutionState(CONTINUOUS | (SYSTEM_REQUIRED if wanted else 0)) != 0


async def stay_awake() -> None:
    """Keeps the PC awake while it is plugged in. After a few minutes on battery it may sleep, so the battery is not drained.

    Short interruptions are ignored: a loose charger must not send an idle PC to sleep.
    """
    asked, on_battery = None, 0
    try:
        while True:
            on_battery = 0 if read_power().plugged_in else on_battery + 1
            wanted = on_battery == 0 or (asked is True and on_battery < LET_GO_AFTER)
            if wanted != asked:
                if ask_to_stay_awake(wanted):
                    log.info("Plugged in: keeping the PC awake" if wanted else "On battery: the PC may sleep")
                    asked = wanted
                else:
                    log.warning("Windows refused the request to stay awake")
            await asyncio.sleep(CHECK_SECONDS)
    finally:
        ask_to_stay_awake(False)
