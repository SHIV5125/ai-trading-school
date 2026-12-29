"""Keeps this PC awake while the worker runs, so the dashboard and the practice training go on."""
import ctypes
import logging
import sys

log = logging.getLogger("power")
CONTINUOUS, SYSTEM_REQUIRED = 0x80000000, 0x00000001


def stay_awake() -> None:
    """Asks Windows not to sleep when idle. The screen may still turn off, and closing the lid still sleeps.

    Changes no setting: Windows drops the request when the calling thread ends.
    """
    if sys.platform != "win32":
        return
    if ctypes.windll.kernel32.SetThreadExecutionState(CONTINUOUS | SYSTEM_REQUIRED):
        log.info("Keeping the PC awake")
    else:
        log.warning("Windows refused the request to stay awake")
