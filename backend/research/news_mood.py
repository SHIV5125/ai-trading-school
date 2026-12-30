"""How do the world's newspapers write about the coins? Counts and tone from GDELT's daily files (free, open, since 2013). Plan and marks: docs/findings.md, "The mood of the world's news".

    python -m research.news_mood collect OUT.npz 20170801 20261229     about 100 GB pass through, only numbers are kept: run it on Kaggle, not at home
    python -m research.news_mood check OUT.npz
    python -m research.news_mood strength OUT.npz | result OUT.npz     needs data/attention.npz for the prices, stops before the exam period
"""
import io
import re
import sys
import time
import zipfile
from concurrent.futures import ProcessPoolExecutor
from email.utils import parsedate_to_datetime

import httpx
import numpy as np

ADDRESS = "https://data.gdeltproject.org/gkg/{}.gkg.csv.zip"
# Only names that mean nothing else ("ripple effect", "avalanche" and "stellar" would count wrong articles). They are looked for in the address of an article, which holds its headline.
WORDS = {"BTCUSDT": "bitcoin|btc", "ETHUSDT": "ethereum", "XRPUSDT": "xrp", "LTCUSDT": "litecoin", "DOGEUSDT": "dogecoin", "ADAUSDT": "cardano", "SOLUSDT": "solana", "BNBUSDT": "bnb|binance", "LINKUSDT": "chainlink",
         "DOTUSDT": "polkadot", "XMRUSDT": "monero", "SHIBUSDT": "shiba", "crypto": "crypto|cryptocurrency|cryptocurrencies|blockchain"}
THEMES = {"shares": "ECON_STOCKMARKET", "inflation": "ECON_INFLATION", "everything": ""}
NAMES = [*WORDS, *THEMES]
FOUND = {name: re.compile(rf"(?<![a-z])(?:{words})(?![a-z])") for name, words in WORDS.items()}
ANY = re.compile("|".join(WORDS.values()))
MARK = 3.0


def count(lines) -> np.ndarray:
    """For every name: articles, and the sums of tone, positive and negative words over them (in percent of all words)."""
    total = np.zeros((len(NAMES), 4))
    for line in lines:
        cells = line.rstrip("\n").split("\t")
        try:
            articles, (tone, good, bad) = int(cells[1]), map(float, cells[7].split(",")[:3])
        except (IndexError, ValueError):
            continue  # the line with the names of the columns, or a broken one
        row = articles * np.array([1, tone, good, bad])
        address = cells[10].lower() if len(cells) > 10 else ""
        if ANY.search(address):
            for k, name in enumerate(WORDS):
                if FOUND[name].search(address):
                    total[k] += row
        for k, theme in enumerate(THEMES.values(), len(WORDS)):
            if theme in cells[3]:
                total[k] += row
    return total


def one_day(day: str) -> tuple[str, np.ndarray, float]:
    """`late`: hours between the end of the day and the moment the file came out. Not a number when the day is missing."""
    for pause in (5, 20, 60, 0):
        try:
            reply = httpx.get(ADDRESS.format(day), timeout=120, headers={"User-Agent": "trading-research/1.0"})
            if reply.status_code == 404:
                break
            reply.raise_for_status()
            with zipfile.ZipFile(io.BytesIO(reply.content)) as packed, packed.open(packed.namelist()[0]) as file:
                numbers = count(io.TextIOWrapper(file, encoding="utf-8", errors="replace", newline="\n"))
            ends = np.datetime64(f"{day[:4]}-{day[4:6]}-{day[6:]}") + np.timedelta64(1, "D")
            came = np.datetime64(parsedate_to_datetime(reply.headers["last-modified"]).replace(tzinfo=None))
            return day, numbers, float((came - ends) / np.timedelta64(1, "h"))
        except (httpx.HTTPError, zipfile.BadZipFile, KeyError):
            time.sleep(pause)
    return day, np.full((len(NAMES), 4), np.nan), float("nan")


def collect(out: str, first: str, last: str, computers: int = 6) -> None:
    iso = lambda d: np.datetime64(f"{d[:4]}-{d[4:6]}-{d[6:]}")
    days = np.arange(iso(first), iso(last) + np.timedelta64(1, "D"))
    numbers, late, began = np.full((len(days), len(NAMES), 4), np.nan), np.full(len(days), np.nan), time.time()
    save = lambda: np.savez_compressed(out, days=days, names=np.array(NAMES), numbers=numbers, late=late)
    with ProcessPoolExecutor(computers) as pool:
        for n, (day, row, hours) in enumerate(pool.map(one_day, [str(d).replace("-", "") for d in days])):
            numbers[n], late[n] = row, hours
            if n % 100 == 99:
                save()
                print(f"{(time.time() - began) / 60:.0f} min: {day}, {np.isnan(late[:n + 1]).sum()} days missing", flush=True)
    save()


def check(file: str) -> None:
    f = np.load(file)
    articles = f["numbers"][:, :, 0]
    print(len(f["days"]), "days, missing", int(np.isnan(f["late"]).sum()), "| hours late: usual", np.nanmedian(f["late"]), "most", np.nanmax(f["late"]), "| later than 24 hours:", int((f["late"] > 24).sum()))
    years = f["days"].astype("datetime64[Y]").astype(int) + 1970
    for k, name in enumerate(f["names"]):
        print(f"{name:12}", *(f"{y}: {np.nanmean(articles[years == y, k]):.0f}" for y in np.unique(years)))


def weekly_mood(file: str) -> np.ndarray:
    """Per coin and week, like `weeks` in attention.py: how much friendlier the articles of the week were than those of the four weeks before. A file that came out more than 24 hours late counts as missing."""
    from research import attention
    f, monday = np.load(file), attention.weeks()[0]
    start = int((attention.FIRST - f["days"][0]) / np.timedelta64(1, "D"))
    numbers = np.where((f["late"] <= 24)[:, None, None], f["numbers"], np.nan)[start:]
    coins = [list(f["names"]).index(c) for c in attention.PAGES]
    n = len(numbers) // 7
    week = np.nansum(numbers[:n * 7, coins].reshape(n, 7, len(coins), 4), axis=1)  # weeks, coins, numbers
    tone = lambda x: x[..., 1] / np.where(x[..., 0] > 0, x[..., 0], np.nan)  # without an article there is no opinion
    use = ((monday - attention.FIRST) / np.timedelta64(7, "D")).astype(int)
    return np.nan_to_num(np.array([tone(week[w]) - tone(week[w - attention.BEFORE:w].sum(axis=0)) for w in use]).T)


if __name__ == "__main__":
    what, file, *rest = sys.argv[1:]
    if what == "collect":
        collect(file, *rest)
    elif what == "check":
        check(file)
    else:
        from research import attention
        monday, _, gain = attention.weeks()
        mood = weekly_mood(file)
        if what == "strength":
            attention.strength(monday, mood, gain, mark=MARK)
        else:
            print({k: round(float(v), 4) if not isinstance(v, bool) else v for k, v in attention.marks(monday, mood, gain, mark=MARK).items()})
            print("correlation, for information", [round(float(np.corrcoef(mood[c], gain[c])[0, 1]), 3) for c in range(2)])
