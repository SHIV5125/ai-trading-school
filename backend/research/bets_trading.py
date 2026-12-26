"""Does the growth of open bets earn money after costs? Data stops the day before the exam period.

Run from backend: python -m research.bets_trading     The plan and pass mark are in docs/findings.md.
Importing other_traders_bets downloads its data and repeats its measurement first.
"""
import asyncio
import io
import zipfile

import httpx
import numpy as np

from app.market_data.binance import BASE_URL, get_with_retry
from research import other_traders_bets as bets

T, K, DAY, FIRST = bets.T, bets.K, bets.DAY, bets.FIRST
BEGIN, SPLIT, END = bets.START - FIRST, bets.PRACTICE - FIRST, T - 2
HOLD = 3


async def download():
    """Funding paid by buyers per day and coin, and the number of trades per day and coin."""
    funding, trades, gate = np.full((T, K), np.nan), np.full((T, K), np.nan), asyncio.Semaphore(8)
    months = np.arange(np.datetime64("2021-12"), np.datetime64("2025-03")).astype(str)
    async with httpx.AsyncClient(timeout=30) as c:
        async def paid(k, month):
            name = f"{bets.COINS[k]}-fundingRate-{month}.zip"
            url = f"https://data.binance.vision/data/futures/um/monthly/fundingRate/{bets.COINS[k]}/{name}"
            async with gate:
                for attempt in range(6):
                    try:
                        r = await c.get(url)
                        if r.status_code == 404:
                            return
                        r.raise_for_status()
                        break
                    except httpx.HTTPError:
                        await asyncio.sleep(2**attempt)
                else:
                    raise SystemExit(f"could not download {name}")
            archive = zipfile.ZipFile(io.BytesIO(r.content))
            for line in archive.read(archive.namelist()[0]).decode().splitlines():
                cells = line.split(",")
                if cells[0].isdigit() and 0 <= (d := int(cells[0]) // DAY - FIRST) < T:
                    funding[d, k] = np.nan_to_num(funding[d, k]) + float(cells[2])

        async def counted(k):
            start = bets.START - 60
            while start < bets.STOP:
                async with gate:
                    rows = (await get_with_retry(c, f"{BASE_URL}/api/v3/klines", {"symbol": bets.COINS[k], "interval": "1d",
                            "startTime": start * DAY, "endTime": bets.STOP * DAY - 1, "limit": 1000})).json()
                if not rows:
                    return
                for r in rows:
                    trades[r[0] // DAY - FIRST, k] = float(r[8])
                start = rows[-1][0] // DAY + 1

        coins = [k for k in range(K) if np.isfinite(bets.bets["contracts"][:, k]).any()]
        await asyncio.gather(*(paid(k, m) for k in coins for m in months), *map(counted, coins))
    return funding, trades


funding, trades = asyncio.run(download())
print("\ncoin-days with funding:", int(np.isfinite(funding).sum()))
growth = bets.change(bets.bets["contracts"], 7)
volume = bets.mean(bets.dollars, 30)
ok = np.isfinite(growth) & np.isfinite(funding) & np.isfinite(volume) & bets.clean
ok &= np.argsort(np.argsort(np.where(ok, -volume, np.inf), axis=1), axis=1) < 50
move = np.zeros((T, K))
move[:-2] = bets.opens[2:] / bets.opens[1:-1] - 1
swap = np.zeros((T, K), bool)
swap[:-2] = bets.broken[2:] | bets.broken[1:-1]
move[~np.isfinite(move) | swap] = 0
pay = np.zeros((T, K))
pay[:-1] = np.nan_to_num(funding[1:])


def run(signal, cost=0.0025):
    have = ok & np.isfinite(signal)
    n, w = have.sum(1), np.zeros((T, K))
    order = np.argsort(np.where(have, signal, np.inf), axis=1)
    for t in np.flatnonzero(n >= 30):
        w[t, order[t, :10]] = 0.05
        w[t, order[t, n[t] - 10 : n[t]]] = -0.05
    total, held = np.cumsum(w, axis=0), np.zeros((T, K))
    held[HOLD - 1 :] = total[HOLD - 1 :] / HOLD
    held[HOLD:] -= total[:-HOLD] / HOLD
    swapped = np.abs(np.diff(held, axis=0, prepend=np.zeros((1, K)))).sum(1)
    return (held * move).sum(1) - (held * pay).sum(1) - swapped * cost, swapped


def stats(r):
    value = np.cumprod(1 + r)
    return r.mean() * 365, r.mean() / r.std() * np.sqrt(365), (1 - value / np.maximum.accumulate(np.maximum(value, 1))).max()


real, swapped = run(growth)
start = int(np.flatnonzero(ok.sum(1) >= 30)[0]) + HOLD
periods = {"practice": (start, SPLIT), "picking": (SPLIT, END)}
print("starts", np.datetime64(int(FIRST + start), "D"), "| usable coins", int(np.median(ok.sum(1)[start:END])), "| swapped per day", f"{swapped[start:END].mean():.1%}")
random, fake = np.random.default_rng(0), []
for _ in range(500):
    moved = np.full((T, K), np.nan)
    moved[BEGIN:] = np.roll(growth[BEGIN:], int(random.integers(60, T - BEGIN - 60)), axis=0)
    r = run(moved)[0]
    fake.append([stats(r[a:b])[1] for a, b in periods.values()])
fake, passed = np.array(fake), True
for i, (name, (a, b)) in enumerate(periods.items()):
    year, sharpe, drop = stats(real[a:b])
    lucky = (fake[:, i] >= sharpe).mean()
    good = year > 0 and sharpe >= 1 and lucky <= 0.05
    passed &= good
    print(f"{name}: {year:+.1%} a year, Sharpe {sharpe:+.2f}, worst drop {drop:.0%}, wrong dates as good {lucky:.1%} -> {'ok' if good else 'NOT ok'}")
print("PASS" if passed else "FAIL")
print("explanation only, not used for the verdict:")
for cost in (0, 0.0005, 0.001, 0.0015):
    r = run(growth, cost)[0]
    print(f"  cost {cost:.2%} per side:", *(f"{n} {stats(r[a:b])[0]:+.1%} (Sharpe {stats(r[a:b])[1]:+.2f})" for n, (a, b) in periods.items()))
spike = np.log(trades) - np.log(bets.mean(trades, 30))
left = np.full((T, K), np.nan)
for t in range(BEGIN, T):
    use = np.isfinite(growth[t]) & np.isfinite(spike[t])
    if use.sum() >= 10:
        x, y = bets.rank(spike[t, use]), bets.rank(growth[t, use])
        left[t, use] = y - np.polyval(np.polyfit(x, y, 1), x)
for name, s in (("open bets", growth), ("trade count", spike), ("open bets without trade count", left)):
    pair = bets.test(s, bets.futures[1])[1][0]
    print(f"  {name:30}", *(f"{r:+.3f} (t {t:+.1f})" for r, t in pair))
