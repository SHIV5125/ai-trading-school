"""Starts and stops the big AI on a second PC, one with a strong graphics card that somebody also works on.

Run from backend: python -m research.second_pc start | stop | status | get     (get: only fetch the questions and answers)

It only asks an AI about past days (past_days.py) and uploads the answers. It never trades. "stop" ends everything it started and frees the graphics
card; an AI program that was already on the PC is left alone, because this one uses its own copy on another port. Nothing starts by itself.
Setting up: docs/second-pc.md
"""
import ctypes
import json
import os
import shutil
import subprocess
import sys
import time
from ctypes import wintypes
from pathlib import Path

import httpx

from app.analyst.cloud import git
from research import past_days

ROOT = Path(__file__).parents[2]
MODEL, PORT = "gpt-oss:20b", 11500
ADDRESS = f"http://127.0.0.1:{PORT}"
PATIENCE = 300  # seconds. On the laptop the search for the graphics card alone takes 2 minutes
HOME = ROOT / "data" / "second-pc"  # what is running, and the logs
ANSWERS = ROOT / "data" / "past-days"
BRANCH = "https://SHIV5125@github.com/SHIV5125/ai-trading-school.git"
HIDDEN = getattr(subprocess, "CREATE_NO_WINDOW", 0) | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)


def who_is(pid: int) -> str | None:
    """Name and start time of a running program, so that a number Windows has given to another program is never mistaken for ours."""
    windows = ctypes.WinDLL("kernel32", use_last_error=True)
    windows.OpenProcess.restype = wintypes.HANDLE
    windows.OpenProcess.argtypes = wintypes.DWORD, wintypes.BOOL, wintypes.DWORD
    windows.GetExitCodeProcess.argtypes = wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD)
    windows.GetProcessTimes.argtypes = wintypes.HANDLE, *[ctypes.POINTER(wintypes.FILETIME)] * 4
    windows.QueryFullProcessImageNameW.argtypes = wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR, ctypes.POINTER(wintypes.DWORD)
    windows.CloseHandle.argtypes = (wintypes.HANDLE,)
    if not (process := windows.OpenProcess(0x1000, False, pid)):  # only allowed to ask for basic facts
        return None
    try:
        code, path, size, times = wintypes.DWORD(), ctypes.create_unicode_buffer(1024), wintypes.DWORD(1024), [wintypes.FILETIME() for _ in range(4)]
        known = windows.GetExitCodeProcess(process, code) and windows.GetProcessTimes(process, *times) and windows.QueryFullProcessImageNameW(process, 0, path, size)
        if not known or code.value != 259:  # 259: still running
            return None
        return f"{Path(path.value).name} {(times[0].dwHighDateTime << 32) + times[0].dwLowDateTime}"
    finally:
        windows.CloseHandle(process)


def running() -> dict[str, int]:
    """Our programs that are running now."""
    file = HOME / "running.json"
    known = json.loads(file.read_text(encoding="utf-8")) if file.exists() else {}
    return {name: p["pid"] for name, p in known.items() if who_is(p["pid"]) == p["who"]}


def launch(name: str, command: list[str], **extra: str) -> subprocess.Popen:
    with open(HOME / f"{name}.log", "ab") as log:
        process = subprocess.Popen(command, cwd=ROOT / "backend", stdin=subprocess.DEVNULL, stdout=log, stderr=log, creationflags=HIDDEN, env={**os.environ, **extra})
    file = HOME / "running.json"
    known = json.loads(file.read_text(encoding="utf-8")) if file.exists() else {}
    known[name] = {"pid": process.pid, "who": who_is(process.pid)}
    file.write_text(json.dumps(known), encoding="utf-8")
    return process


def find_ollama() -> str:
    usual = Path(os.environ.get("LOCALAPPDATA", "")) / "Programs" / "Ollama" / "ollama.exe"
    if found := shutil.which("ollama") or (str(usual) if usual.exists() else None):
        return found
    raise SystemExit("Ollama is not installed on this PC. See docs/second-pc.md")


def end(pid: int) -> None:
    subprocess.run(["taskkill", "/PID", str(pid), "/T", "/F"], capture_output=True, creationflags=HIDDEN)


def get_answers() -> None:
    """The newest questions and answers. Without the setting for line ends, Git on Windows changes every file and then refuses to update them."""
    if not (ANSWERS / ".git").exists():
        ANSWERS.parent.mkdir(exist_ok=True)
        git(ROOT, "clone", "-q", "--config", "core.autocrlf=false", "--single-branch", "--branch", "past-days", BRANCH, str(ANSWERS))
        git(ANSWERS, "config", "user.name", "SHIV5125")
        git(ANSWERS, "config", "user.email", "SHIV5125@users.noreply.github.com")
    git(ANSWERS, "pull", "-q", "--rebase", "origin", "past-days")


def models_there(server: subprocess.Popen) -> list[str]:
    """Waits until the AI program answers, and returns the AIs on this PC."""
    until = time.monotonic() + PATIENCE
    while time.monotonic() < until:
        if server.poll() is not None:
            raise SystemExit(f"The AI program ended at once. See {HOME / 'ai.log'}")
        try:
            return [m["name"] for m in httpx.get(f"{ADDRESS}/api/tags", timeout=5).raise_for_status().json()["models"]]
        except httpx.HTTPError:
            time.sleep(1)
    raise SystemExit(f"The AI program did not answer within {PATIENCE // 60} minutes. See {HOME / 'ai.log'}")


def start(model: str) -> None:
    if (ROOT / "backend" / ".env").exists():
        raise SystemExit("This is the PC that trades. Start this on the other PC.")
    if "asking" in running():
        return status()
    stop(quiet=True)
    get_answers()
    HOME.mkdir(parents=True, exist_ok=True)
    server = launch("ai", [find_ollama(), "serve"], OLLAMA_HOST=f"127.0.0.1:{PORT}")
    try:
        print("The AI program is starting. It looks for the graphics card first, which can take 2 minutes.", flush=True)
        have = models_there(server)
        if model not in have:
            raise SystemExit(f"{model} is not on this PC yet. Get it with: ollama pull {model}")
        (HOME / "asking.log").unlink(missing_ok=True)
        launch("asking", [sys.executable, "-u", "-m", "research.past_days", "ask", model, str(ANSWERS), "--address", ADDRESS])
    except BaseException:
        end(server.pid)
        raise
    print(f"Started. {model} works in the background.")


def stop(quiet: bool = False) -> None:
    """First the AI, which frees the graphics card at once. The asking program then loses its connection, saves its answers and ends."""
    ours = running()
    if "ai" in ours:
        end(ours["ai"])
    if "asking" in ours:
        until = time.monotonic() + 60
        while time.monotonic() < until and "asking" in running():
            time.sleep(0.2)
        if "asking" in (left := running()):
            end(left["asking"])
    if left := running():
        raise SystemExit(f"STILL RUNNING: {left}. Stop these in the Task Manager.")
    (HOME / "running.json").unlink(missing_ok=True)
    if not quiet:
        print("Stopped. Nothing of AI Trading School is running on this PC, and the graphics card is free." if ours else "Nothing was running.")


def status() -> None:
    ours, done = running(), len(list((ANSWERS / "picks" / past_days.MODELS[MODEL]).glob("*.json")))
    print(f"{'Running' if 'asking' in ours else 'Not running'}. {done} of {len(past_days.dates())} days answered.")
    if (log := HOME / "asking.log").exists():
        print("\n".join(log.read_text(encoding="utf-8", errors="replace").splitlines()[-3:]))


if __name__ == "__main__":
    what = sys.argv[1] if len(sys.argv) > 1 else "status"
    if what not in ("start", "stop", "status", "get"):
        raise SystemExit(__doc__)
    {"start": lambda: start(sys.argv[2] if len(sys.argv) > 2 else MODEL), "stop": stop, "status": status, "get": get_answers}[what]()
