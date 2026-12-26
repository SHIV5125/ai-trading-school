"""Do other traders' bets predict prices? Binance futures data, 1 December 2021 to 10 February 2025 (before the exam).

Run from backend: python -m research.other_traders_bets     The plan and pass mark are in docs/findings.md.
"""
import asyncio
import io
import zipfile
from pathlib import Path

import httpx
import numpy as np

from app.market_data.binance import BASE_URL, get_with_retry
from app.market_data.coins import TRAINING_SYMBOLS as COINS

DAY = 86_400_000

day_of = lambda s: int(np.datetime64(s, "D").astype(int))
FIRST, START, PRACTICE, STOP = map(day_of, ("2017-08-17", "2021-12-01", "2023-03-01", "2025-02-11"))
T, K, DAYS = STOP - FIRST, len(COINS), STOP - START
CACHE = Path(__file__).parents[2] / "data" / "research" / "bets.npz"
CACHE.parent.mkdir(parents=True, exist_ok=True)
FIELDS = ("contracts", "dollars", "top_accounts", "top_positions", "crowd")


def last_row(content: bytes) -> list[float]:
    """The newest reading of the day. Everything in it was public before the next day began."""
    archive = zipfile.ZipFile(io.BytesIO(content))
    rows = [line.split(",") for line in archive.read(archive.namelist()[0]).decode().splitlines()[1:] if line]
    row = max(rows, key=lambda r: r[0])
    return [float(v) if v not in ("", '""') else np.nan for v in row[2:7]]


async def download():
    data = np.load(CACHE)["data"] if CACHE.exists() else np.full((DAYS, K, len(FIELDS)), np.nan)
    tried = np.load(CACHE)["tried"] if CACHE.exists() else np.zeros((DAYS, K), bool)
    gate, count, failed = asyncio.Semaphore(16), 0, 0
    async with httpx.AsyncClient(timeout=30, limits=httpx.Limits(max_connections=16)) as c:
        async def one(d, k):
            nonlocal count, failed
            date = str(np.datetime64(START + d, "D"))
            async with gate:
                for attempt in range(4):
                    try:
                        r = await c.get(f"https://data.binance.vision/data/futures/um/daily/metrics/{COINS[k]}/{COINS[k]}-metrics-{date}.zip")
                        if r.status_code == 200:
                            data[d, k] = last_row(r.content)
                        elif r.status_code != 404:
                            raise httpx.TransportError(str(r.status_code))
                        tried[d, k] = True
                        count += 1
                        return
                    except (httpx.TransportError, zipfile.BadZipFile, ValueError, IndexError):
                        await asyncio.sleep(2**attempt)
                failed += 1

        # Skip coins with no data at all: check one day a quarter first.
        probe = [(d, k) for k in range(K) for d in range(0, DAYS, 90) if not tried[d, k]]
        await asyncio.gather(*(one(d, k) for d, k in probe))
        coins = [k for k in range(K) if np.isfinite(data[:, k, 0]).any()]
        print("coins with data:", len(coins), flush=True)
        for a in range(0, DAYS, 60):
            await asyncio.gather(*(one(d, k) for d in range(a, min(a + 60, DAYS)) for k in coins if not tried[d, k]))
            np.savez(CACHE, data=data, tried=tried)
            print(np.datetime64(START + min(a + 60, DAYS) - 1, "D"), count, "files, failed", failed, flush=True)


async def daily_prices():
    """Open, close and dollars traded per day and coin, from the first day to the day before the exam."""
    fields, gate = np.full((3, T, K), np.nan), asyncio.Semaphore(6)
    async with httpx.AsyncClient(timeout=30) as c:
        async def one(k):
            start = FIRST
            while start < STOP:
                async with gate:
                    rows = (await get_with_retry(c, f"{BASE_URL}/api/v3/klines", {"symbol": COINS[k], "interval": "1d",
                            "startTime": start * DAY, "endTime": STOP * DAY - 1, "limit": 1000})).json()
                if not rows:
                    return
                for r in rows:
                    fields[:, r[0] // DAY - FIRST, k] = float(r[1]), float(r[4]), float(r[7])
                start = rows[-1][0] // DAY + 1

        await asyncio.gather(*map(one, range(K)))
    return fields


opens, close, dollars = asyncio.run(daily_prices())
print("coins with prices:", int(np.isfinite(close).any(0).sum()), "of", K, flush=True)
asyncio.run(download())
raw = np.load(CACHE)["data"]
bets = {n: np.full((T, K), np.nan) for n in FIELDS}
for f, name in enumerate(FIELDS):
    v = raw[:, :, f].copy()
    v[~(v > 0)] = np.nan
    bets[name][START - FIRST :] = np.log(v)
broken = np.zeros((T, K), bool)  # token swaps: no signal or outcome may span one
broken[1:] = np.abs(np.log(opens[1:] / close[:-1])) > np.log(2)


def mean(v, n):
    out = np.full_like(v, np.nan)
    out[n - 1 :] = np.lib.stride_tricks.sliding_window_view(v, n, axis=0).mean(-1)
    return out


def change(v, n):
    out = np.full_like(v, np.nan)
    out[n:] = v[n:] - v[:-n]
    return out


signals = {
    "Money in bets, 1-day change": change(bets["contracts"], 1), "Money in bets, 7-day change": change(bets["contracts"], 7),
    "Money in bets vs trading": bets["dollars"] - np.log(mean(dollars, 30)),
    "Crowd leans up": bets["crowd"], "Crowd leans up, 7-day change": change(bets["crowd"], 7),
    "Big traders lean up": bets["top_positions"], "Big traders minus crowd": bets["top_positions"] - bets["crowd"],
}
log, clean = np.log(close), ~(mean(broken * 1.0, 31) > 0)
month = np.array([str(np.datetime64(FIRST + t, "D"))[:7] for t in range(T)])
rank = lambda v: np.argsort(np.argsort(v)).astype(float)
PARTS = ((START - FIRST, PRACTICE - FIRST), (PRACTICE - FIRST, T))


def fair(x, y, g):
    """Rank correlation, with a t value from whole months, so days inside one month do not count as independent."""
    x, y = rank(x), rank(y)
    x, y = (x - x.mean()) / x.std(), (y - y.mean()) / y.std()
    m = np.bincount(np.unique(g, return_inverse=True)[1], x * y)
    return (x * y).mean(), m.sum() / np.sqrt((m**2).sum())


def outcome(ahead):
    future = np.full((T, K), np.nan)
    future[: -ahead - 1] = log[ahead:-1] - np.log(opens[1:-ahead])  # buy at the next open
    spans = np.zeros((T, K), bool)
    for j in range(1, ahead + 1):
        spans[:-j] |= broken[j:]
    future[spans] = np.nan
    return future


def test(s, future):
    """((r, t) practice, (r, t) picking) for timing and for picking coins, and whether each passes."""
    ok = np.isfinite(s) & np.isfinite(future) & clean
    n = ok.sum(1, keepdims=True)
    ok &= n >= 10
    rel = lambda v: v - np.where(ok, v, 0).sum(1, keepdims=True) / np.maximum(n, 1)
    found = []
    for x, y in ((s, future), (rel(s), rel(future))):
        pair = []
        for a, b in PARTS:
            use = ok.copy()
            use[:a] = use[b:] = False
            pair.append(fair(x[use], y[use], np.broadcast_to(month[:, None], (T, K))[use]))
        found.append((pair, abs(pair[0][1]) > 3 and abs(pair[1][1]) > 2 and pair[0][1] * pair[1][1] > 0))
    return found


futures = {ahead: outcome(ahead) for ahead in (1, 7)}
print("coin-days with data:", int(np.isfinite(bets["contracts"]).sum()))
random, passes, tries, a = np.random.default_rng(0), 0, 0, START - FIRST
for _ in range(15):  # signals moved to the wrong dates: nothing should pass
    shift = int(random.integers(60, DAYS - 60))
    for s in signals.values():
        moved = s.copy()
        moved[a:] = np.roll(s[a:], shift, axis=0)
        for future in futures.values():
            for _, passed in test(moved, future):
                passes, tries = passes + passed, tries + 1
print(f"CHECK on wrong dates: {passes} of {tries} passed ({passes / tries:.1%})")
for ahead, future in futures.items():
    print(f"\nNEXT {ahead} DAY(S)                 TIMING practice   picking    | PICKING COINS practice   picking   passes?")
    for name, s in signals.items():
        found = test(s, future)
        cells = [f"{r:+.3f} ({t:+4.1f})" for pair, _ in found for r, t in pair]
        print(f"{name:30}", cells[0], cells[1], " |      ", cells[2], cells[3], "  ", " + ".join(w for w, (_, p) in zip(("TIMING", "PICKING"), found) if p) or "no")
