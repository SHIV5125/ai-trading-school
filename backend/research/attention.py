"""Do Bitcoin and Ethereum rise after more people look them up? (Liu and Tsyvinski, 2018.) Plan and marks: docs/findings.md, "Attention". Stops before the exam period.

    python -m research.attention get | strength | result        Wikipedia's page views and Binance's daily prices go to data/attention.npz
"""
import sys
from pathlib import Path

import httpx
import numpy as np

FILE = Path(__file__).parents[2] / "data" / "attention.npz"
PAGES = {"BTCUSDT": "Bitcoin", "ETHUSDT": "Ethereum"}
FIRST, STOP = np.datetime64("2017-08-21"), np.datetime64("2025-02-10")  # both are Mondays; the exam begins on 11 February 2025
PAPER, HALF = np.datetime64("2018-09-03"), np.datetime64("2021-11-29")  # the first Monday after the paper came out, and the middle of the time since then
BEFORE, COST = 4, 0.0015  # weeks to compare with, as in the paper; one purchase or sale


def get() -> None:
    days = np.arange(FIRST, STOP)
    views, close = np.full((2, len(days)), np.nan), np.full((2, len(days)), np.nan)
    with httpx.Client(timeout=60, headers={"User-Agent": "trading-research/1.0"}) as client:
        for c, (coin, page) in enumerate(PAGES.items()):
            url = f"https://wikimedia.org/api/rest_v1/metrics/pageviews/per-article/en.wikipedia/all-access/user/{page}/daily/{str(FIRST).replace('-', '')}/{str(STOP - 1).replace('-', '')}"
            for row in client.get(url).raise_for_status().json()["items"]:
                views[c, (np.datetime64(f"{row['timestamp'][:4]}-{row['timestamp'][4:6]}-{row['timestamp'][6:8]}") - FIRST).astype(int)] = row["views"]
            at = int(FIRST.astype("datetime64[ms]").astype(np.int64))
            while at < int(STOP.astype("datetime64[ms]").astype(np.int64)):
                rows = client.get("https://data-api.binance.vision/api/v3/klines", params={"symbol": coin, "interval": "1d", "startTime": at, "limit": 1000}).raise_for_status().json()
                for row in rows:
                    if (d := (np.datetime64(row[0], "ms").astype("datetime64[D]") - FIRST).astype(int)) < len(days):
                        close[c, d] = float(row[4])
                at = rows[-1][0] + 86_400_000
    np.savez_compressed(FILE, days=days, views=views, close=close)
    print(len(days), "days, missing views", int(np.isnan(views).sum()), "missing prices", int(np.isnan(close).sum()), "views a day", np.nanmedian(views, axis=1))


def weeks() -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Per week (Monday to Sunday): its Monday, how much more the page was read than in the four weeks before, and the coin's gain in the 7 days from the end of the Monday AFTER the week,
    because the numbers of a day come out some hours after it."""
    f = np.load(FILE)
    days, views, close = f["days"], f["views"], f["close"]
    n = len(days) // 7
    week = np.nansum(views[:, :n * 7].reshape(2, n, 7), axis=2)
    use = np.arange(BEFORE, n - 2)
    more = np.array([np.log(week[:, w] / week[:, w - BEFORE:w].mean(axis=1)) for w in use]).T
    gain = np.array([close[:, (w + 2) * 7] / close[:, (w + 1) * 7] - 1 for w in use]).T
    return days[use * 7], more, gain


def timing(more: np.ndarray, gain: np.ndarray) -> np.ndarray:
    """What the rule earned each week beyond a trader who always owns the same share: owns the coin after a week with more readers than usual, otherwise cash, minus costs. One number a week for both coins."""
    own = (more > 0).astype(float)
    costs = COST * np.abs(np.diff(own, axis=1, prepend=0))
    return ((own - own.mean(axis=1, keepdims=True)) * gain - costs).mean(axis=0)


def t(x: np.ndarray) -> float:
    return float(x.mean() / (x.std(ddof=1) / len(x) ** 0.5))


def marks(monday: np.ndarray, more: np.ndarray, gain: np.ndarray, mark: float = 2) -> dict:
    x = timing(more, gain)
    parts = {"first half": x[monday < HALF].mean(), "second half": x[monday >= HALF].mean(), "Bitcoin": timing(more[:1], gain[:1]).mean(), "Ethereum": timing(more[1:], gain[1:]).mean()}
    return {"weeks": len(x), "a year": x.mean() * 52, "t": t(x), **{k: v * 52 for k, v in parts.items()}, "passed": bool(t(x) > mark and min(parts.values()) > 0)}


def strength(monday: np.ndarray, more: np.ndarray, gain: np.ndarray, rounds: int = 2000, mark: float = 2) -> None:
    """The real page views stay in order, the weekly gains of both coins are shuffled together (no skill left), then an effect as large as `link` is put in. 0.18 is my rough estimate of the effect in the paper, not a number quoted from it."""
    luck, usual = np.random.default_rng(1), gain.std(axis=1, keepdims=True)
    z = (more - more.mean(axis=1, keepdims=True)) / more.std(axis=1, keepdims=True)
    for link in (0, 0.05, 0.1, 0.18, 0.25):
        passed = sum(marks(monday, more, gain[:, luck.permutation(gain.shape[1])] + link * usual * z, mark)["passed"] for _ in range(rounds))
        print(f"link {link}: passes in {passed / rounds:.1%}")


if __name__ == "__main__":
    if sys.argv[1] == "get":
        get()
    else:
        monday, more, gain = weeks()
        since = monday >= PAPER
        if sys.argv[1] == "strength":
            print("weeks", int(since.sum()), "share of weeks with more readers than usual", (more[:, since] > 0).mean(axis=1).round(2))
            strength(monday[since], more[:, since], gain[:, since])
        else:
            print("since the paper", {k: round(float(v), 4) if not isinstance(v, bool) else v for k, v in marks(monday[since], more[:, since], gain[:, since]).items()})
            print("correlation, for information", [round(float(np.corrcoef(more[c, since], gain[c, since])[0, 1]), 3) for c in range(2)])
