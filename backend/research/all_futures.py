"""Daily futures candles and funding fees of the coins in data/daily_all.npz, ended contracts included. Free, needs no database.

Run from backend: python -m research.all_futures        downloads to data/daily_futures.npz, stops before the exam period
                  python -m research.all_futures --fill  afterwards: adds days that are missing in the monthly files
Everything comes from Binance's public archive, one small file per coin and month.
"""
import csv
import io
import sys
import zipfile
from concurrent.futures import ThreadPoolExecutor

import httpx
import numpy as np

from research.all_coins import FILE as SPOT, FILES, fetch, folders
from research.toolkit import DAYS, FIRST, STOP

FILE = SPOT.with_name("daily_futures.npz")
KINDS = {"klines": "data/futures/um/monthly/klines/{0}/1d/", "fees": "data/futures/um/monthly/fundingRate/{0}/"}
PREFIXES = ("", "1000", "1000000", "1M")  # 1000PEPE is a contract on 1000 PEPE: the price changes are the same


def rows(key: str) -> list[list[str]]:
    with zipfile.ZipFile(io.BytesIO(fetch(f"{FILES}/{key}").content)) as z:
        return [r for r in csv.reader(io.TextIOWrapper(z.open(z.namelist()[0]))) if r[0].isdigit()]


def fee_day(milliseconds: int) -> int:
    """The day whose holders pay. A fee at 00:00 belongs to those who held during the day before; files show it a few milliseconds late."""
    return (milliseconds - 60_000) // 86_400_000 - FIRST


def main() -> None:
    names = np.load(SPOT)["names"].tolist()
    contracts = {n.rstrip("/").split("/")[-1] for n in folders("data/futures/um/monthly/klines/")}
    pairs = [(k, p + n) for k, n in enumerate(names) for p in PREFIXES if p + n in contracts]
    months = {str(np.datetime64(d, "D"))[:7] for d in range(FIRST, STOP)}
    opens, closes, fees = (np.full((len(names), DAYS), np.nan) for _ in range(3))
    with ThreadPoolExecutor(24) as pool:
        lists = list(pool.map(lambda job: [x for x in folders(KINDS[job[2]].format(job[1])) if x.endswith(".zip") and x[-11:-4] in months],
                              [(k, c, kind) for k, c in pairs for kind in KINDS]))
        jobs = [(k, kind, key) for (k, kind), keys in zip([(k, kind) for k, _ in pairs for kind in KINDS], lists) for key in keys]
        print(len(pairs), "contracts,", len(jobs), "files", flush=True)
        for n, ((k, kind, _), found) in enumerate(zip(jobs, pool.map(lambda job: rows(job[2]), jobs))):
            for r in found:
                day = int(r[0]) // 86_400_000 - FIRST if kind == "klines" else fee_day(int(r[0]))
                if 0 <= day < DAYS:  # nothing from the exam period is kept
                    if kind == "fees":
                        fees[k, day] = np.nan_to_num(fees[k, day]) + float(r[2])
                    elif float(r[7]) > 0:
                        opens[k, day], closes[k, day] = float(r[1]), float(r[4])
            if n % 4000 == 0:
                print(n, "files", flush=True)
    np.savez_compressed(FILE, names=np.array(names), open=opens, close=closes, fees=fees)
    known = np.isfinite(closes)
    print(f"{known.any(1).sum()} coins, {known.sum():,} coin-days, fees missing on {np.mean(~np.isfinite(fees[known])):.2%} of them")


def fill() -> None:
    """The monthly files leave out some days (February and April 2022) and the first fees of three coins. The daily files and the exchange have them."""
    d = dict(np.load(FILE))
    contracts = {n.rstrip("/").split("/")[-1] for n in folders("data/futures/um/monthly/klines/")}
    contract = {n: next((p + n for p in PREFIXES if p + n in contracts), None) for n in d["names"].tolist()}
    jobs = []
    for k in range(len(d["names"])):
        known = np.flatnonzero(np.isfinite(d["close"][k]))
        if len(known):
            holes = np.setdiff1d(np.arange(known[0], known[-1]), known)
            if len(holes) <= 10:  # a longer break is a real one
                jobs += [(k, int(t)) for t in holes]

    def one(job):
        name, date = contract[d["names"][job[0]]], np.datetime64(FIRST + job[1], "D")
        try:
            return rows(f"data/futures/um/daily/klines/{name}/1d/{name}-1d-{date}.zip")
        except Exception as error:
            return str(error)[:80]

    with ThreadPoolExecutor(8) as pool:
        found = list(pool.map(one, jobs))
    filled = 0
    for (k, t), r in zip(jobs, found):
        if isinstance(r, list) and r and float(r[0][7]) > 0:
            d["open"][k, t], d["close"][k, t] = float(r[0][1]), float(r[0][4])
            filled += 1
    print(f"{filled} of {len(jobs)} missing days filled")
    for name in d["names"].tolist():
        k = d["names"].tolist().index(name)
        prices, fees = np.flatnonzero(np.isfinite(d["close"][k])), np.flatnonzero(np.isfinite(d["fees"][k]))
        if not len(prices) or (len(fees) and fees[0] - prices[0] < 5):
            continue
        end, start, new = (FIRST + (int(fees[0]) if len(fees) else DAYS)) * 86_400_000 + 60_000, (FIRST + int(prices[0])) * 86_400_000, {}
        while True:
            page = httpx.get("https://fapi.binance.com/fapi/v1/fundingRate", params={"symbol": contract[name], "startTime": start, "endTime": end - 1, "limit": 1000}, timeout=30).json()
            if not isinstance(page, list) or not page:
                break
            for r in page:
                new[fee_day(r["fundingTime"])] = new.get(fee_day(r["fundingTime"]), 0.0) + float(r["fundingRate"])
            start = page[-1]["fundingTime"] + 1
        days = [t for t in new if 0 <= t < DAYS and not np.isfinite(d["fees"][k, t])]
        d["fees"][k, days] = [new[t] for t in days]
        print(name, "fees of", len(days), "days added")
    np.savez_compressed(FILE, **d)


if __name__ == "__main__":
    fill() if "--fill" in sys.argv else main()
