"""449 public trading strategies at once, part 1: run them. The scripts come from strangers: this part runs only on a GitHub computer without write access
(.github/workflows/public-strategies.yml), the scripts themselves without internet. Plan and marks: docs/findings.md, "449 public trading strategies at once".

    python research/public_strategies.py candles FOLDER          prices up to the exam, from Binance
    python research/public_strategies.py check SCRIPTS           lists the scripts that may run
    python research/public_strategies.py run SCRIPTS FOLDER OUT [HOW_MANY]
    python research/public_strategies.py one SCRIPT FOLDER COIN LAST OUT      one strategy, one coin (started by "run")
"""
import ast
import csv
import json
import os
import re
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

COINS = {"BTCUSDT": "BTC", "ETHUSDT": "ETH"}
FIRST, HALF, EXAM = 1502928000000, 1677628800000, 1739232000000  # 17 August 2017, 1 March 2023, 11 February 2025 (sealed), in milliseconds
FRAMES = {"15m": "15", "30m": "30", "1h": "60", "2h": "120", "4h": "240", "6h": "360", "8h": "480", "12h": "720", "1d": "1D", "3d": "3D", "1w": "1W", "1M": "1M"}
ALLOWED = ("pynecore", "lib", "enum", "dataclasses", "typing", "math", "__future__")
FORBIDDEN = {"exec", "eval", "compile", "__import__", "globals", "locals", "vars", "getattr", "setattr", "delattr", "breakpoint", "open", "input"}
PATIENCE = 900  # seconds for one strategy on one coin


def candles(folder: Path) -> None:
    import httpx
    folder.mkdir(parents=True, exist_ok=True)
    with httpx.Client(base_url=os.environ.get("BINANCE_URL", "https://data-api.binance.vision"), timeout=30) as client:
        for coin in COINS:
            for frame, name in FRAMES.items():
                rows, start = [], FIRST
                while start < EXAM:
                    answer = client.get("/api/v3/klines", params={"symbol": coin, "interval": frame, "startTime": start, "endTime": EXAM - 1, "limit": 1000})
                    answer.raise_for_status()
                    part = answer.json()
                    rows += [r[:6] for r in part if r[6] < EXAM]  # a week or month that ends inside the exam is not used
                    if len(part) < 1000:
                        break
                    start = part[-1][0] + 1
                    time.sleep(0.05)
                with open(folder / f"{coin}_{name}.csv", "w", newline="") as file:
                    csv.writer(file).writerows([["timestamp", "open", "high", "low", "close", "volume"], *([int(r[0]) // 1000, *r[1:]] for r in rows)])
                print(coin, name, len(rows), flush=True)


def also_called(name: str) -> tuple[str, ...]:
    """A day is "1D" in some scripts and "D" in others, and the library knows only the exact word it was given."""
    return (name, name[1:]) if name in ("1D", "1W", "1M") else (name,)


def what_failed(errors: str) -> str:
    """The last line of an error, and the last places it came through."""
    lines = errors.strip().splitlines() or ["stopped"]
    places = [f"{Path(p[1]).name}:{p[2]}" for line in lines if (p := re.match(r'\s*File "([^"]+)", line (\d+)', line))]
    return f"{lines[-1][:300]} [{' > '.join(places[-3:])}]"


def why_not(source: str) -> str:
    """Empty when a script only calculates. Its own words for prices are called `open` and `input` too: these are fine when they come from the calculation library."""
    try:
        tree = ast.parse(source)
    except SyntaxError:
        return "cannot be read"
    known = set()
    for node in ast.walk(tree):
        names = [a.name for a in node.names] if isinstance(node, ast.Import) else [node.module or ""] if isinstance(node, ast.ImportFrom) else []
        for name in names:
            if name.split(".")[0] not in ALLOWED:
                return f"uses {name}"
        if isinstance(node, ast.ImportFrom) and (node.module or "").startswith("pynecore"):
            known |= {a.asname or a.name for a in node.names}
    for node in ast.walk(tree):
        if isinstance(node, ast.Name) and node.id in FORBIDDEN - known:
            return f"uses {node.id}"
        if isinstance(node, ast.Attribute) and node.attr.startswith("__") and node.attr.endswith("__"):
            return f"uses {node.attr}"
    return ""


def looks_ahead(source: str) -> bool:
    return "lookahead_on" in source


def one(script: Path, folder: Path, coin: str, last: int, out: Path) -> None:
    import numpy as np
    from pynecore.core.data_converter import DataConverter
    from pynecore.core.script_runner import ScriptRunner
    from pynecore.core.syminfo import SymInfo
    from pynecore.types.ohlcv import OHLCV
    sys.path.insert(0, str(script.parent))
    rows = np.loadtxt(folder / f"{coin}_240.csv", delimiter=",", skiprows=1)
    rows = rows[rows[:, 0] * 1000 < last]
    bars = [OHLCV(timestamp=int(t) * 1000, open=o, high=h, low=lo, close=c, volume=v) for t, o, h, lo, c, v in rows.tolist()]
    market = SymInfo(prefix="BINANCE", ticker=coin, currency="USDT", basecurrency=COINS[coin], description=coin, period="240", type="crypto", mintick=0.01, pricescale=100,
                     minmove=1, pointvalue=1.0, mincontract=0.00001, timezone="UTC", volumetype="base", opening_hours=[], session_starts=[], session_ends=[])
    others = {}
    if "request." in script.read_text(encoding="utf-8"):
        for name in FRAMES.values():  # its own copies, cut at the same moment
            copy = out.parent / f"{out.stem}-data" / f"BINANCE_{coin}_{name}.csv"
            copy.parent.mkdir(exist_ok=True)
            lines = (folder / f"{coin}_{name}.csv").read_text().splitlines()
            copy.write_text("\n".join([lines[0], *(x for x in lines[1:] if int(x.split(",")[0]) * 1000 < last)]))
            DataConverter().convert_to_ohlcv(copy, provider="BINANCE", symbol=coin)
            others |= dict.fromkeys(also_called(name), copy.with_suffix(""))
    runner = ScriptRunner(script, bars, market, last_bar_index=len(bars) - 1, last_bar_time=bars[-1].timestamp, security_data=others or None,
                          settings={"initial_capital": 1e9, "margin_long": 0, "margin_short": 0, "commission_value": 0, "slippage": 0, "calc_on_order_fills": False})
    trades = []
    for _, _, closed in runner.run_iter():
        trades += [(t.entry_bar_index, t.exit_bar_index, t.entry_price, t.exit_price, t.size) for t in closed]
    still_open = [(t.entry_bar_index, len(bars), t.entry_price, bars[-1].close, t.size) for t in getattr(runner.script.position, "open_trades", [])]
    table = np.array(trades + still_open, dtype=float).reshape(-1, 5)
    np.savez_compressed(out, trades=table, still_open=len(still_open), candles=len(bars))


def run(scripts: Path, folder: Path, out: Path, how_many: int) -> None:
    out.mkdir(parents=True, exist_ok=True)
    notes, jobs = {}, []
    libraries = {p: why_not(p.read_text(encoding="utf-8")) for p in (scripts / "lib").rglob("*.py")}
    bad = {p.relative_to(scripts).with_suffix("").as_posix().replace("/", "."): why for p, why in libraries.items() if why}
    chosen = sorted(scripts.glob("strategy_*.py"))
    for script in chosen[:: max(1, len(chosen) // how_many)] if how_many else chosen:
        source = script.read_text(encoding="utf-8")
        why = why_not(source) or next((f"library {name} {reason}" for name, reason in bad.items() if name in source), "")
        notes[script.stem] = {"not allowed": why, "looks ahead": looks_ahead(source)}
        if not why:
            jobs += [(script, coin, last, name) for coin in COINS for last, name in ((EXAM, "all"), (HALF, "half"))]

    def work(job) -> None:
        script, coin, last, name = job
        began, target = time.time(), out / f"{script.stem}--{coin}--{name}.npz"
        try:
            done = subprocess.run([sys.executable, __file__, "one", str(script), str(folder), coin, str(last), str(target)], capture_output=True, text=True, timeout=PATIENCE,
                                  env={"PATH": os.environ["PATH"], "LD_LIBRARY_PATH": os.environ.get("LD_LIBRARY_PATH", ""), "HOME": "/tmp", "PYTHONPATH": str(scripts), "PYNE_NO_LOGO": "1"})
            error = "" if done.returncode == 0 else what_failed(done.stderr)
        except subprocess.TimeoutExpired:
            error = "too slow"
        notes[script.stem][f"{coin} {name}"] = error or f"{time.time() - began:.0f} s"

    with ThreadPoolExecutor(os.cpu_count() or 4) as pool:
        for i, _ in enumerate(pool.map(work, jobs)):
            if i % 100 == 0:
                print(i, "of", len(jobs), flush=True)
    (out / "notes.json").write_text(json.dumps(notes, indent=1), encoding="utf-8")
    print("scripts", len(notes), "not allowed", sum(bool(n["not allowed"]) for n in notes.values()), "look ahead", sum(n["looks ahead"] for n in notes.values()),
          "ran", sum(str(n.get("BTCUSDT all", "")).endswith(" s") for n in notes.values()), flush=True)


if __name__ == "__main__":
    what, *rest = sys.argv[1:]
    if what == "candles":
        candles(Path(rest[0]))
    elif what == "check":
        found = {p.name: why_not(p.read_text(encoding="utf-8")) for p in sorted(Path(rest[0]).rglob("*.py"))}
        print(len(found), "scripts,", sum(map(bool, found.values())), "not allowed:", {k: v for k, v in found.items() if v and k.startswith("strategy_")})
    elif what == "run":
        run(Path(rest[0]).resolve(), Path(rest[1]).resolve(), Path(rest[2]).resolve(), int(rest[3]) if len(rest) > 3 else 0)
    else:
        one(Path(rest[0]), Path(rest[1]), rest[2], int(rest[3]), Path(rest[4]))
