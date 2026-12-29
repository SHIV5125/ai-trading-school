"""Measures whether daily information predicts Bitcoin and Ethereum, the same way for everybody. Needs no database.

A program for a new idea only prepares the information; see example.py. It always gets:
- prices that stop before the exam period, so nobody can use the exam by accident
- a check on wrong dates, where almost nothing may pass, and on a planted link that should be found
- costs, and a comparison with simply holding both coins

`python -m research.NAME --check` runs the checks only, without showing the result.
"""
import sys
import time

import httpx
import numpy as np

from app.market_data.binance import BASE_URL

day_of = lambda date: int(np.datetime64(date, "D").astype(int))
FIRST, STOP = day_of("2017-08-17"), day_of("2025-02-11")  # the exam begins at STOP: never load prices after it
DAYS, COST, TRIES = STOP - FIRST, 0.0015, 500
COINS = ("BTCUSDT", "ETHUSDT")
client = httpx.Client(timeout=60, follow_redirects=True)


def get(url: str, **params) -> httpx.Response:
    """Downloads with a few more tries after a problem."""
    for attempt in range(6):
        try:
            return client.get(url, params=params).raise_for_status()
        except httpx.HTTPError as error:
            print("retry", type(error).__name__, flush=True)
            time.sleep(2 * 2**attempt)
    raise SystemExit(f"could not download {url}")


def prices() -> tuple[np.ndarray, np.ndarray]:
    """Opening and closing prices, (coins, days). Days run from 00:00 to 00:00 UTC."""
    opens, closes = np.full((2, len(COINS), DAYS), np.nan)
    for k, symbol in enumerate(COINS):
        start = FIRST
        while start < STOP:
            rows = get(f"{BASE_URL}/api/v3/klines", symbol=symbol, interval="1d", startTime=start * 86_400_000, endTime=STOP * 86_400_000 - 1, limit=1000).json()
            for r in rows:
                day = r[0] // 86_400_000 - FIRST
                opens[k, day], closes[k, day] = float(r[1]), float(r[4])
            start = rows[-1][0] // 86_400_000 + 1
    return opens, closes


def newest_known(values: dict[str, float], days_late: int) -> np.ndarray:
    """For every day, the newest value that was already public. `days_late` is the time from the date of a value to its publication.

    Be careful here: a value used before it was public is the most common way to find something that is not there.
    """
    known = sorted((day_of(date) + days_late, value) for date, value in values.items())
    days, numbers = np.array([d for d, _ in known]), np.array([v for _, v in known], dtype=float)
    at = np.searchsorted(days, FIRST + np.arange(DAYS), side="right") - 1
    return np.where(at >= 0, numbers[at], np.nan)


def unusual(values: np.ndarray, days: int = 90) -> np.ndarray:
    """How far each value is above its own average of the days before, so above zero means unusually high."""
    out = np.full(DAYS, np.nan)
    for d in range(days, DAYS):
        before = values[d - days : d]
        if np.isfinite(before).mean() > 0.5 and before[np.isfinite(before)].std() > 0:
            out[d] = (values[d] - np.nanmean(before)) / np.nanstd(before)
    return out


unit = lambda v: (v - v.mean()) / v.std()
rank = lambda v: unit(np.argsort(np.argsort(v)).astype(float))
month = np.array([str(np.datetime64(FIRST + d, "D"))[:7] for d in range(DAYS)])


def moves(opens: np.ndarray, ahead: int) -> np.ndarray:
    """The price change that can still be earned after each day: from the next open to the open `ahead` days later."""
    out = np.full(opens.shape, np.nan)
    out[:, : -ahead - 1] = np.log(opens[:, ahead + 1 :] / opens[:, 1:-ahead])
    return out


def link(signal: np.ndarray, future: np.ndarray, a: int, b: int) -> tuple[float, float]:
    """Rank correlation, with a t value from whole months, because days in one month are not independent."""
    products, months = [], []
    for x, y in zip(signal, future):
        use = np.isfinite(x) & np.isfinite(y)
        use[:a] = use[b:] = False
        products.append(rank(x[use]) * rank(y[use]))
        months.append(month[use])
    p = np.concatenate(products)
    sums = np.bincount(np.unique(np.concatenate(months), return_inverse=True)[1], p)
    return p.mean(), sums.sum() / np.sqrt((sums**2).sum())


def judge(signal: np.ndarray, future: np.ndarray) -> tuple[list[tuple[float, float]], bool]:
    known = np.flatnonzero(np.isfinite(signal).any(axis=0))
    first, last = int(known[0]), int(known[-1]) + 1
    parts = [link(signal, future, *part) for part in ((first, last), (first, (first + last) // 2), ((first + last) // 2, last))]
    return parts, parts[0][1] > 3 and parts[1][0] > 0 and parts[2][0] > 0


def trade(held: np.ndarray, opens: np.ndarray) -> tuple[float, float, float]:
    """Total profit, Sharpe and worst drop after costs, with half the money for each coin."""
    change = np.nan_to_num(np.exp(moves(opens, 1)) - 1)
    gain = (held * change - np.abs(np.diff(held, axis=1, prepend=0)) * COST).mean(axis=0)
    money = np.r_[1, np.cumprod(1 + gain)]
    return money[-1] - 1, gain.mean() / gain.std() * np.sqrt(365), 1 - (money / np.maximum.accumulate(money)).min()


def test_signal(name: str, signal: np.ndarray, ahead: int = 1) -> bool:
    """Tests one claim: a signal above zero at the end of a day means that prices rise over the next `ahead` days.

    `signal` has one number per day, or (coins, days). Not a number means unknown. Turn it around when low values should mean rising prices.
    """
    signal = np.broadcast_to(signal, (len(COINS), DAYS)).astype(float)
    opens, _ = prices()
    future, random, wrong, planted = moves(opens, ahead), np.random.default_rng(0), 0, 0
    strength = 0.1 * np.nan_to_num(future / np.nanstd(future, axis=1, keepdims=True))
    for _ in range(TRIES):
        wrong += judge(np.roll(signal, int(random.integers(60, DAYS - 60)), axis=1), future)[1]
        planted += judge(np.where(np.isfinite(signal), random.standard_normal(DAYS) + strength, np.nan), future)[1]
    known = np.isfinite(signal).any(axis=0)
    print(f"\n{name}: known on {known.sum()} days from {np.datetime64(FIRST + int(np.flatnonzero(known)[0]), 'D')}, above zero on {np.mean(signal[np.isfinite(signal)] > 0):.0%}")
    print(f"  CHECK: wrong dates {wrong} of {TRIES} passed, a planted link of 0.1 found {planted / TRIES:.0%} of the time")
    if "--check" in sys.argv:
        return False
    parts, linked = judge(signal, future)
    print("  LINK: " + ", ".join(f"{part} {r:+.3f} (t {t:+.1f})" for part, (r, t) in zip(("whole", "first half", "second half"), parts)))
    begin = int(np.flatnonzero(known)[0])
    results = [trade(held[:, begin:], opens[:, begin:]) for held in ((signal > 0).astype(float), np.ones_like(signal))]
    for who, (total, sharpe, drop) in zip(("signal", "holding"), results):
        print(f"  {who:8} {total:+9.1%} after costs, Sharpe {sharpe:+.2f}, worst drop {drop:.0%}")
    paid = results[0][0] > max(0, results[1][0]) and results[0][1] > results[1][1]
    passed = bool(linked and paid and wrong <= TRIES / 100)
    print("  RESULT:", "PASS, now let the skeptic try to break it" if passed else "FAIL",
          f"(link: {'yes' if linked else 'no'}, beats holding: {'yes' if paid else 'no'}, wrong dates fine: {'yes' if wrong <= TRIES / 100 else 'no'})")
    return passed
