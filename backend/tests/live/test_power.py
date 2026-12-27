"""The worker keeps the PC awake."""
import ctypes
import sys

import pytest

from app.live.power import CONTINUOUS, SYSTEM_REQUIRED, stay_awake


@pytest.mark.skipif(sys.platform != "win32", reason="Windows only")
def test_windows_is_asked_not_to_sleep():
    kernel = ctypes.windll.kernel32
    try:
        stay_awake()
        # Setting a new state returns the one before it.
        assert kernel.SetThreadExecutionState(CONTINUOUS) & 0xFFFFFFFF == CONTINUOUS | SYSTEM_REQUIRED
    finally:
        kernel.SetThreadExecutionState(CONTINUOUS)
