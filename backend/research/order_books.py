"""Do waiting buyers and sellers predict Bitcoin and Ethereum? Stops before the exam period.

Run from backend: python -m research.order_books     The plan and pass mark are in docs/findings.md.
`--days N` only tries the program on a few days and shows no result.
"""
import io
import sys
import time
import zipfile
from concurrent.futures import ThreadPoolExecutor

import httpx
import numpy as np

from app.market_data.binance import BASE_URL

DAY, CANDLE = 86_400_000, 14_400_000
day_of = lambda s: int(np.datetime64(s, "D").astype(int))
FIRST, STOP = day_of("2023-01-01"), day_of("2025-02-11")
if "--days" in sys.argv:
    STOP = FIRST + int(sys.argv[sys.argv.index("--days") + 1])
COINS, NEAR, COST = ("BTCUSDT", "ETHUSDT"), (1.0, 5.0), 0.0015
T = (STOP - FIRST) * 6
client = httpx.Client(timeout=60, limits=httpx.Limits(max_connections=16))


def get(url, **params):
    for attempt in range(7):
        try:
            reply = client.get(url, params=params)
            if reply.status_code == 404:
                return None
            return reply.raise_for_status()
        except httpx.HTTPError:
            time.sleep(2**attempt)
    raise SystemExit(f"could not download {url}")


def day(job):
    """Average lean of the book per 4-hour candle: +1 only buyers, -1 only sellers."""
    symbol, d = job
    out = np.full((6, len(NEAR)), np.nan)
    name = f"{symbol}-bookDepth-{np.datetime64(d, 'D')}"
    reply = get(f"https://data.binance.vision/data/futures/um/daily/bookDepth/{symbol}/{name}.zip")
    if reply is None:
        return out
    archive = zipfile.ZipFile(io.BytesIO(reply.content))
    books = {}
    for line in archive.read(archive.namelist()[0]).decode().splitlines()[1:]:
        when, away, _, dollars = line.split(",")
        books.setdefault(when, {})[float(away)] = float(dollars)
    sums, counts = np.zeros((6, len(NEAR))), np.zeros((6, len(NEAR)))
    for when, book in books.items():
        hour, minute = int(when[11:13]), int(when[14:16])
        if hour % 4 == 3 and minute >= 55:
            continue
        for k, away in enumerate(NEAR):
            buy, sell = book.get(-away), book.get(away)
            if buy and sell:
                sums[hour // 4, k] += (buy - sell) / (buy + sell)
                counts[hour // 4, k] += 1
    enough = counts >= 60  # at least about half an hour of snapshots
    out[enough] = sums[enough] / counts[enough]
    return out


def opens(symbol):
    out, start, end = np.full(T + 8, np.nan), FIRST * DAY, FIRST * DAY + (T + 8) * CANDLE
    while start < end:
        rows = get(f"{BASE_URL}/api/v3/klines", symbol=symbol, interval="4h", startTime=start, endTime=end - 1, limit=1000).json()
        if not rows:
            break
        for r in rows:
            out[(r[0] - FIRST * DAY) // CANDLE] = float(r[1])
        start = rows[-1][0] + CANDLE
    return np.log(out)


def recent(v, n=180):
    """Average of the last 30 days, at least half of them known."""
    known = np.isfinite(v)
    total, count = np.r_[0, np.cumsum(np.where(known, v, 0))], np.r_[0, np.cumsum(known)]
    a, b = np.maximum(np.arange(len(v)) + 1 - n, 0), np.arange(len(v)) + 1
    number = count[b] - count[a]
    return np.where(number >= n // 2, (total[b] - total[a]) / np.maximum(number, 1), np.nan)


unit = lambda v: (v - v.mean()) / v.std()
rank = lambda v: unit(np.argsort(np.argsort(v)).astype(float))
month = np.array([str(np.datetime64(FIRST + t // 6, "D"))[:7] for t in range(T)])


def link(xs, ys, a, b):
    products, months = [], []
    for x, y in zip(xs, ys):
        use = np.isfinite(x) & np.isfinite(y)
        use[:a] = use[b:] = False
        products.append(rank(x[use]) * rank(y[use]))
        months.append(month[use])
    p = np.concatenate(products)
    sums = np.bincount(np.unique(np.concatenate(months), return_inverse=True)[1], p)
    return p.mean(), sums.sum() / np.sqrt((sums**2).sum())


def judge(xs, ys):
    parts = [link(xs, ys, *p) for p in ((90, T), (90, (T + 90) // 2), ((T + 90) // 2, T))]
    return parts, parts[0][1] > 3 and parts[1][0] > 0 and parts[2][0] > 0


def trade(xs, ys):
    good = np.all(np.isfinite(xs), axis=0) & np.all(np.isfinite(ys), axis=0)
    moves = np.exp(np.array([y[good] for y in ys])) - 1
    held = np.array([(x[good] > 0).astype(float) for x in xs])
    for name, h in (("signal", held), ("holding", np.ones_like(held))):
        gain = (h * moves - np.abs(np.diff(h, axis=1, prepend=0)) * COST).mean(axis=0)
        free = (h * moves).mean(axis=0)
        money = np.r_[1, np.cumprod(1 + gain)]
        print(f"    {name:8} {money[-1] - 1:+8.1%}  Sharpe {gain.mean() / gain.std() * np.sqrt(2190):+.2f}  worst drop {1 - (money / np.maximum.accumulate(money)).min():.0%}"
              f"  without costs Sharpe {free.mean() / free.std() * np.sqrt(2190):+.2f}")


jobs = [(s, d) for s in COINS for d in range(FIRST, STOP)]
with ThreadPoolExecutor(8) as pool:
    lean = np.concatenate(list(pool.map(day, jobs))).reshape(len(COINS), T, len(NEAR))
price = np.array([opens(s) for s in COINS])
print("candles", T, "| missing book:", np.isnan(lean).mean(axis=(1, 2)).round(3), "| missing price:", np.isnan(price[:, : T + 7]).mean(axis=1).round(4))
if "--days" in sys.argv:
    print("sample lean:", lean[:, :6].round(3).tolist())
    raise SystemExit
futures = {"4 hours": price[:, 2 : T + 2] - price[:, 1 : T + 1], "24 hours": price[:, 7 : T + 7] - price[:, 1 : T + 1]}
signals = {f"within {a:.0f}%": np.array([lean[c, :, k] - recent(lean[c, :, k]) for c in range(len(COINS))]) for k, a in enumerate(NEAR)}
random = np.random.default_rng(0)
for ahead, ys in futures.items():
    wrong = planted = 0
    for n in range(300):
        xs = np.roll(signals[f"within {NEAR[n % 2]:.0f}%"], int(random.integers(200, T - 200)), axis=1)
        wrong += judge(xs, ys)[1]
        planted += judge(random.standard_normal(ys.shape) + 0.05 * (np.nan_to_num(ys) / np.nanstd(ys)), ys)[1]
    print(f"\nNEXT {ahead}. CHECK: wrong dates {wrong} of 300 passed, planted link of 0.05 found {planted / 3:.0f}%")
    for name, xs in signals.items():
        parts, ok = judge(xs, ys)
        print(f"  {name}: " + ", ".join(f"{n} {r:+.3f} (t {t:+.1f})" for n, (r, t) in zip(("whole", "first half", "second half"), parts)), "LINK" if ok else "no")
for name, xs in signals.items():
    print(f"\nTRADING {name}, changed every 4 hours")
    trade(xs, futures["4 hours"])
