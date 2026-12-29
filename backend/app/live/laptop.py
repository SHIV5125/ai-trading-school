"""Is there enough memory and disk space left on this PC?"""
import ctypes
import shutil
import sys
from pathlib import Path

LEAST_MEMORY, LEAST_DISK = 0.4, 10  # GB
PROJECT = Path(__file__).parents[3]


class _Memory(ctypes.Structure):
    _fields_ = [("length", ctypes.c_ulong), ("load", ctypes.c_ulong)] + [(name, ctypes.c_ulonglong) for name in (
        "total", "free", "total_page", "free_page", "total_virtual", "free_virtual", "free_extended")]


def free_memory() -> float | None:
    """GB of memory that programs can still use, or None when this is not Windows."""
    if sys.platform != "win32":
        return None
    memory = _Memory(length=ctypes.sizeof(_Memory))
    return memory.free / 1e9 if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(memory)) else None


def free_disk() -> float:
    """GB left on the fuller one of the project's disk and the user's disk."""
    return min(shutil.disk_usage(place).free for place in (PROJECT, Path.home())) / 1e9


def problem() -> str:
    """Empty when everything is fine."""
    memory, disk = free_memory(), free_disk()
    if disk < LEAST_DISK:
        return f"only {disk:.0f} GB of disk space is left."
    if memory is not None and memory < LEAST_MEMORY:
        return f"the memory is almost full ({memory:.1f} GB free). Close a program you do not need."
    return ""
