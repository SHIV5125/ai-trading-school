"""Does collecting funding fees pay with real futures prices? The exam period is only opened if step 1 passes.

Run from backend: python -m research.funding_fees     The plan and pass mark are in docs/findings.md.
"""
import time

import httpx
import numpy as np

DAY = 86_400_000
day_of = lambda s: int(np.datetime64(s, "D").astype(int))
FIRST, PRACTICE, EXAM, STOP = map(day_of, ("2019-11-27", "2023-03-01", "2025-02-11", "2026-12-27"))
T, COINS = STOP - FIRST, ("BTCUSDT", "ETHUSDT")
SPOT, FUTURES = "https://api.binance.com/api/v3/klines", "https://fapi.binance.com/fapi/v1"
IN, OUT, COST, MONEY, ADJUST, FORCED = 0.10, 0.03, 0.0015, 1.5, 0.25, 0.40
client = httpx.Client(timeout=30)


def get(url, **params):
    for attempt in range(5):
        try:
            reply = client.get(url, params=params)
            reply.raise_for_status()
            return reply.json()
        except httpx.HTTPError as error:
            print("retry", type(error).__name__, flush=True)
            time.sleep(2**attempt)
    raise SystemExit(f"could not download {url}")


def candles(url, symbol, end):
    """Open and high of every day before `end`."""
    out, start = np.full((2, T), np.nan), FIRST
    while start < end:
        rows = get(url, symbol=symbol, interval="1d", startTime=start * DAY, endTime=end * DAY - 1, limit=1000)
        if not rows:
            break
        for r in rows:
            out[:, r[0] // DAY - FIRST] = float(r[1]), float(r[2])
        start = rows[-1][0] // DAY + 1
    return out


def fees(symbol, end):
    out, start = np.full(T, np.nan), FIRST * DAY
    while start < end * DAY:
        rows = get(f"{FUTURES}/fundingRate", symbol=symbol, startTime=start, endTime=end * DAY - 1, limit=1000)
        if not rows:
            break
        for r in rows:
            d = r["fundingTime"] // DAY - FIRST
            out[d] = np.nan_to_num(out[d]) + float(r["fundingRate"])
        start = rows[-1]["fundingTime"] + 1
    return out


def follow(spot, future, high, fee, a, b):
    """Daily profit as a share of all the money, from day a to day b, and the number of forced closings."""
    profit, forced, held, size, since = np.zeros(T), 0, False, 0.0, 0.0  # size: coins per dollar of position
    for t in range(a, b):
        recent = fee[t - 30 : t]
        usual = recent.mean() * 365 if np.isfinite(recent).all() else np.nan
        want = held if np.isnan(usual) else usual > IN or (held and usual >= OUT)
        if want != held:  # trade at today's open
            profit[t] -= 2 * COST * (1 if want else size * spot[t])
            held, size, since = want, 1 / spot[t] if want else 0.0, future[t]
        elif held and abs(future[t] / since - 1) >= ADJUST:
            profit[t] -= 2 * COST * abs(1 - size * spot[t])
            size, since = 1 / spot[t], future[t]
        if held:
            forced += high[t] >= since * (1 + FORCED)
            profit[t] += size * ((spot[t + 1] - spot[t]) - (future[t + 1] - future[t]) + np.nan_to_num(fee[t]) * future[t])
    return profit / MONEY, forced


def judge(name, a, b, data):
    parts = [follow(*coin, a, b) for coin in data]
    daily, forced = np.mean([p for p, _ in parts], axis=0)[a:b], sum(n for _, n in parts)
    total = np.cumsum(daily)  # profits are not reinvested
    year, drop = daily.mean() * 365, (np.maximum.accumulate(np.maximum(total, 0)) - total).max()
    good = year > 0.05 and drop < 0.10 and forced == 0
    each = ", ".join(f"{c[:3]} {p[a:b].mean() * 365:+.1%}" for c, (p, _) in zip(COINS, parts))
    print(f"{name}: {year:+.1%} a year ({each}), worst drop {drop:.1%}, forced closings {forced}, "
          f"in {np.mean([(p[a:b] != 0).mean() for p, _ in parts]):.0%} of the days -> {'ok' if good else 'NOT ok'}")
    return good


def load(end):
    data = []
    for symbol in COINS:
        future = candles(f"{FUTURES}/klines", symbol, end)
        data.append((candles(SPOT, symbol, end)[0], future[0], future[1], fees(symbol, end)))
    print("days with everything:", [int(np.isfinite(np.array(d)).all(0).sum()) for d in data], flush=True)
    return data


data = load(EXAM)
ready = max(int(np.flatnonzero(np.isfinite(np.array(d)).all(0))[0]) for d in data) + 30
print("starts", np.datetime64(int(FIRST + ready), "D"))
first = [judge("practice", ready, PRACTICE - FIRST, data), judge("picking ", PRACTICE - FIRST, EXAM - FIRST - 1, data)]
print("STEP 1", "PASS" if all(first) else "FAIL")
if all(first):
    data = load(STOP)
    print("STEP 2", "PASS" if judge("exam    ", EXAM - FIRST, T - 1, data) else "FAIL")
