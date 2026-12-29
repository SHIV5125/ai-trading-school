"""Does Bitcoin moving apart from US shares predict its price? Stops before the exam period.

Run from backend: python -m research.correlation --check   (tests the measurement only, shows no result)
                  python -m research.correlation           (the result)
The plan and pass mark are in docs/findings.md. The share prices are downloaded once.
"""
import csv
import sys

import numpy as np

from research.price_gaps import COINS, DAYS, FIRST, FOLDER, binance, client, day_of, judge, trade

FILE = FOLDER.parent / "correlation" / "sp500.csv"
WEIGHT, WARM_UP, TRIES = 0.94, 60, 500


def shares():
    """The S&P 500 close of every day, not a number when the market was shut."""
    if not FILE.exists():
        FILE.parent.mkdir(parents=True, exist_ok=True)
        FILE.write_bytes(client.get("https://fred.stlouisfed.org/graph/fredgraph.csv", params={"id": "SP500"}).raise_for_status().content)
    closes = np.full(DAYS, np.nan)
    for date, price in list(csv.reader(FILE.open()))[1:]:
        if price and 0 <= day_of(date) - FIRST < DAYS:
            closes[day_of(date) - FIRST] = float(price)
    return closes


def change_in_correlation(coin, stock):
    """Known at the end of each US trading day. Both prices are closes per day; the coin's day ends at 00:00 UTC, after the US close."""
    out, both = np.full(DAYS, np.nan), np.flatnonzero(np.isfinite(coin) & np.isfinite(stock))
    a, b = np.diff(np.log(coin[both])), np.diff(np.log(stock[both]))
    ab = aa = bb = 0.0
    before = np.nan
    for k, (x, y) in enumerate(zip(a, b)):
        ab, aa, bb = WEIGHT * ab + x * y, WEIGHT * aa + x * x, WEIGHT * bb + y * y
        now = ab / np.sqrt(aa * bb)
        if k >= WARM_UP:
            out[both[k + 1]] = now - before
        before = now
    return out


def last_known(x):
    """Every day keeps the newest signal, so weekends and US holidays keep the position."""
    at = np.maximum.accumulate(np.where(np.isfinite(x), np.arange(DAYS), -1))
    return np.where(at >= 0, x[at], np.nan)


def main():
    stock, xs, ys = shares(), [], []
    random = np.random.default_rng(0)
    for name in COINS:
        opens, closes = binance(name)
        daily = closes[23::24]
        x = change_in_correlation(daily, stock)
        cut = 1500  # later prices must not change earlier signals
        fake_coin, fake_stock = daily.copy(), stock.copy()
        fake_coin[cut:] *= np.exp(random.normal(0, 0.1, DAYS - cut))
        fake_stock[cut:] *= np.exp(random.normal(0, 0.1, DAYS - cut))
        fake = change_in_correlation(fake_coin, fake_stock)
        assert np.array_equal(x[:cut], fake[:cut], equal_nan=True) and not np.array_equal(x[cut:], fake[cut:], equal_nan=True)
        xs.append(x)
        start = np.log(np.append(opens, np.full(48, np.nan)))[25::24][:DAYS]  # 01:00 on the day after each signal day
        ys.append(np.append(start[1:] - start[:-1], np.nan))
        first = np.datetime64(FIRST + int(np.flatnonzero(np.isfinite(x))[0]), "D")
        print(f"{name}: {np.isfinite(x).sum()} signals from {first}, usual size {np.nanstd(x):.3f}, falling on {np.mean(x[np.isfinite(x)] < 0):.0%} of them")
    wrong = planted = 0
    for _ in range(TRIES):
        shift = 7 * int(random.integers(9, DAYS // 7 - 9))  # whole weeks, so signals stay on trading days
        wrong += judge([np.roll(x, shift) for x in xs], ys, -1)[1]
        noise = random.standard_normal(DAYS)
        planted += judge([np.where(np.isfinite(x), noise - 0.1 * np.nan_to_num(y) / np.nanstd(y), np.nan) for x, y in zip(xs, ys)], ys, -1)[1]
    print(f"CHECK: wrong dates {wrong} of {TRIES} passed, planted link of 0.1 found {planted / TRIES:.0%}")
    if "--check" in sys.argv:
        return
    parts, linked = judge(xs, ys, -1)
    print("  " + ", ".join(f"{n} {r:+.3f} (t {t:+.1f})" for n, (r, t) in zip(("whole", "first half", "second half"), parts)))
    paid = trade([last_known(x) for x in xs], ys, -1)
    print("  RESULT", "PASS" if linked and paid and wrong <= TRIES / 100 else "no", f"(link: {'yes' if linked else 'no'}, beats holding after costs: {'yes' if paid else 'no'})")


if __name__ == "__main__":
    main()
