"""Daily futures candles and funding fees of the coins in data/daily_all.npz, ended contracts included. Free, needs no database.

Run from backend: python -m research.all_futures        downloads to data/daily_futures.npz, stops before the exam period
Everything comes from Binance's public archive, one small file per coin and month.
"""
import csv
import io
import zipfile
from concurrent.futures import ThreadPoolExecutor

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


if __name__ == "__main__":
    main()
