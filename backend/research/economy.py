"""Does the wider economy predict Bitcoin and Ethereum? Data stops the day before the exam period.

Run from backend: python -m research.economy     The plan and pass mark are in docs/findings.md.
"""
import csv
import io
import time

import httpx
import numpy as np

from app.market_data.binance import BASE_URL

DAY = 86_400_000
day_of = lambda s: int(np.datetime64(s, "D").astype(int))
FIRST, PRACTICE, STOP = map(day_of, ("2017-08-17", "2023-03-01", "2025-02-11"))
T = STOP - FIRST
DAYS_LATE = {"SP500": 1, "VIXCLS": 1, "DGS10": 1, "DTWEXBGS": 7}
client = httpx.Client(timeout=60, follow_redirects=True)


def get(url, **params):
    for attempt in range(6):
        try:
            reply = client.get(url, params=params)
            reply.raise_for_status()
            return reply
        except httpx.HTTPError as error:
            print("retry", type(error).__name__, flush=True)
            time.sleep(5 * 2**attempt)
    raise SystemExit(f"could not download {url}")


def economy(name):
    """The newest value that was already published on each day."""
    rows = list(csv.reader(io.StringIO(get("https://fred.stlouisfed.org/graph/fredgraph.csv", id=name, cosd="2017-06-01", coed="2025-02-10").text)))[1:]
    known = sorted((day_of(d) + DAYS_LATE[name], float(v)) for d, v in rows if v not in ("", "."))
    days, values = np.array([d for d, _ in known]), np.array([v for _, v in known])
    print(name, len(known), "values", flush=True)
    return lambda back: values[np.searchsorted(days, FIRST - back + np.arange(T), side="right") - 1]


def coin(symbol):
    opens, close, start = np.full(T, np.nan), np.full(T, np.nan), FIRST
    while start < STOP:
        rows = get(f"{BASE_URL}/api/v3/klines", symbol=symbol, interval="1d", startTime=start * DAY, endTime=STOP * DAY - 1, limit=1000).json()
        for r in rows:
            opens[r[0] // DAY - FIRST], close[r[0] // DAY - FIRST] = float(r[1]), float(r[4])
        start = rows[-1][0] // DAY + 1
    return np.log(opens), np.log(close)


stocks, fear, rate, dollar = (economy(n) for n in DAYS_LATE)
coins = [coin(s) for s in ("BTCUSDT", "ETHUSDT")]
bitcoin = coins[0][1]
bitcoin_5 = np.full(T, np.nan)
bitcoin_5[5:] = bitcoin[5:] - bitcoin[:-5]
stocks_5 = np.log(stocks(0) / stocks(5))
signals = {
    "US stocks, 5 days": stocks_5, "US stocks, 20 days": np.log(stocks(0) / stocks(20)),
    "Fear (VIX), level": np.log(fear(0)), "Fear (VIX), 5-day change": np.log(fear(0) / fear(5)),
    "Interest rate, 20-day change": rate(0) - rate(20), "Dollar, 20-day change": np.log(dollar(0) / dollar(20)),
    "Stocks minus Bitcoin, 5 days": stocks_5 - bitcoin_5,
}
month = np.array([str(np.datetime64(FIRST + t, "D"))[:7] for t in range(T)])
rank = lambda v: np.argsort(np.argsort(v)).astype(float)


def outcome(ahead):
    moves = []
    for opens, close in coins:
        future = np.full(T, np.nan)
        future[: -ahead - 1] = close[ahead:-1] - opens[1:-ahead]  # buy at the next open
        moves.append(future)
    return np.mean(moves, axis=0)


def fair(x, y, g):
    """Rank correlation, with a t value from whole months, so days inside one month do not count as independent."""
    x, y = rank(x), rank(y)
    x, y = (x - x.mean()) / x.std(), (y - y.mean()) / y.std()
    m = np.bincount(np.unique(g, return_inverse=True)[1], x * y)
    return (x * y).mean(), m.sum() / np.sqrt((m**2).sum())


def test(signal, future):
    pair = []
    for a, b in ((0, PRACTICE - FIRST), (PRACTICE - FIRST, T)):
        use = np.isfinite(signal) & np.isfinite(future)
        use[:a] = use[b:] = False
        pair.append(fair(signal[use], future[use], month[use]))
    return pair, abs(pair[0][1]) > 3 and abs(pair[1][1]) > 2 and pair[0][1] * pair[1][1] > 0


futures = {ahead: outcome(ahead) for ahead in (1, 7)}
random, passes, tries = np.random.default_rng(0), 0, 0
for _ in range(300):
    shift = int(random.integers(60, T - 60))
    for signal in signals.values():
        for future in futures.values():
            passes, tries = passes + test(np.roll(signal, shift), future)[1], tries + 1
print(f"CHECK on wrong dates: {passes} of {tries} passed ({passes / tries:.1%})")
for ahead, future in futures.items():
    print(f"\nNEXT {ahead} DAY(S)                 practice         picking        passes?")
    for name, signal in signals.items():
        pair, passed = test(signal, future)
        print(f"{name:30}", *(f"{r:+.3f} (t {t:+4.1f})" for r, t in pair), "  PASS" if passed else "  no")
