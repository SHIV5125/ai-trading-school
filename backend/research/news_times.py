"""Big US news at a known minute (jobs, inflation, interest rates): what do Bitcoin and Ethereum do, and can it be traded? Plan and marks: docs/findings.md, "Big US news".

    python research/news_times.py get        dates from ALFRED and the Fed, prices from Binance, only before the exam (saved in data/news_times)
    python research/news_times.py strength   what would be found, measured on ordinary days with a made-up move
    python research/news_times.py result
"""
import re
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import httpx
import numpy as np

FOLDER = Path(__file__).resolve().parents[2] / "data" / "news_times"
COINS = ("BTCUSDT", "ETHUSDT")
FIRST, HALF, EXAM = date(2017, 8, 19), datetime(2023, 3, 1, tzinfo=timezone.utc), date(2025, 2, 9)
COST = 0.003  # there and back
MARKS = (-1440, -1, 0, 1, 5, 15, 60, 240, 255, 1455)  # minutes from the news at which a price is needed
MONTHS = {m: i for i, m in enumerate("January February March April May June July August September October November December".split(), 1)}


def new_york(day: date, hour: int, minute: int) -> datetime:
    """Summer time there: from the second Sunday of March to the first Sunday of November."""
    sunday = lambda month, nth: (d := date(day.year, month, 1)) + timedelta(days=(6 - d.weekday()) % 7 + 7 * (nth - 1))
    return datetime(day.year, day.month, day.day, hour + (4 if sunday(3, 2) <= day < sunday(11, 1) else 5), minute, tzinfo=timezone.utc)


def fed_days(page: str) -> set[date]:
    """Last days of the planned meetings, from the calendar (newer years) or the page of one older year."""
    found, text = set(), re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", page))
    for part in re.split(r"(?=\b20\d\d FOMC Meetings)", text):
        if (year := re.match(r"(20\d\d) FOMC Meetings", part)):
            for months, days, rest in re.findall(r"\b([A-Z][a-z]+(?:/[A-Z][a-z]+)?) (\d+(?:-\d+)?)\*? ?(\([a-z ]+\))?", part):
                if (month := next((n for m, n in MONTHS.items() if m.startswith(months.split("/")[-1][:3])), 0)) and "-" in days and not rest:
                    found.add(date(int(year[1]), month, int(days.split("-")[1])))
    for months, days, year in re.findall(r"\b([A-Z][a-z]+(?:/[A-Z][a-z]+)?) (\d+-(?:[A-Z][a-z]+ )?\d+) Meeting - (20\d\d)", text):
        if (month := MONTHS.get(months.split("/")[-1])):
            found.add(date(int(year), month, int(re.split(r"[- ]", days)[-1])))
    return found


def get() -> None:
    FOLDER.mkdir(parents=True, exist_ok=True)
    events = []
    with httpx.Client(timeout=40, follow_redirects=True, headers={"User-Agent": "research-script/1.0"}) as web:
        for kind, number in (("jobs", 50), ("inflation", 10)):
            days = sorted({date.fromisoformat(d) for d in re.findall(r"^(\d{4}-\d\d-\d\d)\s*$", web.get(f"https://alfred.stlouisfed.org/release/downloaddates?rid={number}&ff=txt").text, re.M)})
            events += [(kind, new_york(d, 8, 30)) for d in days if FIRST < d < EXAM]
        pages = [web.get(f"https://www.federalreserve.gov/monetarypolicy/{p}.htm").text for p in ("fomccalendars", *(f"fomchistorical{y}" for y in range(2017, 2021)))]
        events += [("interest", new_york(d, 14, 0)) for d in sorted(set().union(*map(fed_days, pages))) if FIRST < d < EXAM]
    busy = {at.date() for _, at in events}
    ordinary = [("ordinary", at + timedelta(days=shift)) for _, at in events for shift in (-7, 7) if not {(at + timedelta(days=shift + n)).date() for n in (-1, 0, 1)} & busy]
    rows = sorted(events) + sorted(set(ordinary))
    print({k: sum(r[0] == k for r in rows) for k in ("jobs", "inflation", "interest", "ordinary")}, flush=True)

    def price(job) -> list[float]:
        coin, at = job
        start = int(at.timestamp() * 1000)
        ask = lambda first, count: client.get("/api/v3/klines", params={"symbol": coin, "interval": "1m", "startTime": first, "limit": count}).raise_for_status().json()
        near = {(r[0] - start) // 60_000: float(r[1]) for r in ask(start - 60_000, 260)}
        far = {m: r[0] for m in (-1440, 1455) if (r := ask(start + m * 60_000, 1))}
        return [float(far[m][1]) if m in far and far[m][0] - start == m * 60_000 else near.get(m, np.nan) for m in MARKS]

    with httpx.Client(base_url="https://data-api.binance.vision", timeout=30) as client, ThreadPoolExecutor(8) as pool:
        found = np.array(list(pool.map(price, [(c, at) for _, at in rows for c in COINS]))).reshape(len(rows), len(COINS), len(MARKS))
    np.savez_compressed(FOLDER / "prices.npz", kind=np.array([r[0] for r in rows]), at=np.array([int(r[1].timestamp()) for r in rows]), price=found)
    print("prices missing:", int(np.isnan(found).sum()), "of", found.size)


def trades(price: np.ndarray, kind: np.ndarray) -> dict[str, np.ndarray]:
    """The result of every rule at every event, both coins averaged, after costs. NaN where it does not trade."""
    at = {m: price[:, :, i] for i, m in enumerate(MARKS)}
    first = at[15] / at[0] - 1
    kept = lambda gain, when: np.nanmean(np.where(when, gain - COST, np.nan), axis=1) if when.any() else np.full(len(gain), np.nan)
    after = {"4 hours": at[255] / at[15] - 1, "a day": at[1455] / at[15] - 1}
    before, always = at[0] / at[-1440] - 1, np.ones_like(first, bool)
    fed = np.repeat(np.isin(kind, ("interest", "ordinary"))[:, None], price.shape[1], 1)
    return {**{f"rose at first, buy, {k}": kept(v, first > 0) for k, v in after.items()}, **{f"fell at first, buy, {k}": kept(v, first < 0) for k, v in after.items()},
            "buy the day before": kept(before, always), "buy the day before the Fed": kept(before, fed)}


def mean_t(x: np.ndarray) -> tuple[float, float, int]:
    x = x[~np.isnan(x)]
    return float(x.mean()), float(x.mean() / (x.std(ddof=1) / np.sqrt(len(x)))), len(x)


def judge(news: np.ndarray, usual: np.ndarray, early: np.ndarray) -> dict:
    mean, t, n = mean_t(news)
    plain = usual[~np.isnan(usual)]
    better = (mean - plain.mean()) / np.sqrt(np.nanvar(news, ddof=1) / n + plain.var(ddof=1) / len(plain))
    parts = mean_t(news[early])[0], mean_t(news[~early])[0]
    return {"trades": n, "each": mean, "t": t, "better than usual t": float(better), "before 2023-03": parts[0], "after": parts[1], "passed": bool(t > 3 and better > 2 and min(parts) > 0)}


def main(what: str) -> None:
    if what == "get":
        return get()
    saved = np.load(FOLDER / "prices.npz", allow_pickle=False)
    kind, price, early = saved["kind"], saved["price"], saved["at"] < HALF.timestamp()
    ordinary = kind == "ordinary"
    if what == "strength":
        rng, usual = np.random.default_rng(1), trades(price[ordinary], kind[ordinary])
        for name, x in usual.items():
            x, count = x[~np.isnan(x)], int((~np.isnan(trades(price, kind)[name]) & ~ordinary).sum())  # only how many trades there will be
            found = {}
            for extra in (0.0, 0.005, 0.01, 0.015, 0.02):
                draws = [rng.choice(x - x.mean(), count) + extra for _ in range(1000)]
                found[f"+{extra:.1%}"] = float(np.mean([mean_t(d)[1] > 3 for d in draws]))
            print(f"{name}: {count} trades, passes with a real gain after costs of", {k: f"{v:.0%}" for k, v in found.items()})
        return
    move = lambda rows, m: float(np.nanmedian(np.abs(price[rows][:, :, MARKS.index(m)] / price[rows][:, :, MARKS.index(0)] - 1)))
    for k in ("jobs", "inflation", "interest", "ordinary"):
        print(f"{k}: {int((kind == k).sum())} days, usual size of the move after", {f"{m} min": f"{move(kind == k, m):.2%}" for m in (1, 5, 15, 60, 240)})
    found = trades(price, kind)
    for name, x in found.items():
        print(name, {k: round(v, 4) if isinstance(v, float) else v for k, v in judge(x[~ordinary], x[ordinary], early[~ordinary]).items()})


if __name__ == "__main__":
    main(sys.argv[1])
