"""Does the volatility option traders expect predict Bitcoin and Ethereum? Data stops the day before the exam period.

Run from backend: python -m research.expected_volatility     The plan and pass mark are in docs/findings.md.
"""
import time

import httpx
import numpy as np

from app.market_data.binance import BASE_URL

DAY = 86_400_000
day_of = lambda s: int(np.datetime64(s, "D").astype(int))
FIRST, PRACTICE, STOP = map(day_of, ("2021-01-01", "2023-03-01", "2025-02-11"))
T = STOP - FIRST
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


def expected(currency):
    """The index at the end of each day, in % a year."""
    out, end = np.full(T, np.nan), STOP * DAY - 1
    while end:
        page = get("https://www.deribit.com/api/v2/public/get_volatility_index_data", currency=currency,
                   start_timestamp=FIRST * DAY, end_timestamp=end, resolution="1D")["result"]
        for row in page["data"]:
            if 0 <= (d := row[0] // DAY - FIRST) < T:
                out[d] = row[4]
        older = page.get("continuation")
        end = older if older and older < end else None
    return out


def coin(symbol):
    opens, close, start = np.full(T, np.nan), np.full(T, np.nan), FIRST
    while start < STOP:
        rows = get(f"{BASE_URL}/api/v3/klines", symbol=symbol, interval="1d", startTime=start * DAY, endTime=STOP * DAY - 1, limit=1000)
        for r in rows:
            opens[r[0] // DAY - FIRST], close[r[0] // DAY - FIRST] = float(r[1]), float(r[4])
        start = rows[-1][0] // DAY + 1
    return np.log(opens), np.log(close)


def window(v, n, how):
    out = np.full(T, np.nan)
    out[n - 1 :] = how(np.lib.stride_tricks.sliding_window_view(v, n), axis=-1)
    return out


coins = [coin(s) for s in ("BTCUSDT", "ETHUSDT")]
index = np.mean([expected(c) for c in ("BTC", "ETH")], axis=0)
happened = np.mean([window(np.diff(close, prepend=np.nan), 30, np.std) for _, close in coins], axis=0) * np.sqrt(365) * 100
week = np.full(T, np.nan)
week[7:] = np.log(index[7:] / index[:-7])
signals = {"Expected vs its 90-day average": np.log(index / window(index, 90, np.mean)), "Expected, 7-day change": week,
           "Expected minus what happened": index - happened}
have = np.flatnonzero(np.isfinite(index))
print("index days", len(have), "from", np.datetime64(int(FIRST + have[0]), "D"), "to", np.datetime64(int(FIRST + have[-1]), "D"),
      f"| average expected {np.nanmean(index):.0f}%, happened {np.nanmean(happened[have]):.0f}%")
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
for _ in range(500):
    for signal in signals.values():
        a = int(np.flatnonzero(np.isfinite(signal))[0])
        moved = signal.copy()
        moved[a:] = np.roll(signal[a:], int(random.integers(60, T - a - 60)))
        for future in futures.values():
            passes, tries = passes + test(moved, future)[1], tries + 1
print(f"CHECK on wrong dates: {passes} of {tries} passed ({passes / tries:.1%})")
for ahead, future in futures.items():
    print(f"\nNEXT {ahead} DAY(S)                 practice         picking        passes?")
    for name, signal in signals.items():
        pair, passed = test(signal, future)
        print(f"{name:32}", *(f"{r:+.3f} (t {t:+4.1f})" for r, t in pair), "  PASS" if passed else "  no")
