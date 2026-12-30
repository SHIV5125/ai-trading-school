"""Hourly futures candles of every coin in data/daily_futures.npz, ended contracts included. Free, needs no database.

Run from backend: python -m research.hourly_futures      downloads to data/hourly/ (open, low, close, dollars: coins x hours), stops before the exam period
"""
from concurrent.futures import ThreadPoolExecutor

import numpy as np

from research.all_coins import folders
from research.all_futures import FILE as DAILY, PREFIXES, rows
from research.toolkit import STOP

FOLDER, START = DAILY.with_name("hourly"), int(np.datetime64("2019-09-01", "D").astype(int))
HOURS, FIELDS = (STOP - START) * 24, {"open": 1, "low": 3, "close": 4, "dollars": 7}


def load() -> dict[str, np.ndarray]:
    """Read from disk only where it is used."""
    return {"names": np.load(FOLDER / "names.npy")} | {f: np.load(FOLDER / f"{f}.npy", mmap_mode="r") for f in FIELDS}


def month(key: str) -> np.ndarray:
    """Hour number and the four values. Hours without any trading are in it too, with a frozen price and 0 dollars."""
    found = np.array([[int(r[0]) // 3_600_000 - START * 24, *(r[c] for c in FIELDS.values())] for r in rows(key)], dtype=float).reshape(-1, 5)
    return found[(found[:, 0] >= 0) & (found[:, 0] < HOURS)]  # nothing from the exam period is kept


def main() -> None:
    names = np.load(DAILY)["names"].tolist()
    contracts = {n.rstrip("/").split("/")[-1] for n in folders("data/futures/um/monthly/klines/")}
    pairs = [(k, p + n) for k, n in enumerate(names) for p in PREFIXES if p + n in contracts]
    months = {str(np.datetime64(d, "D"))[:7] for d in range(START, STOP)}
    values = {f: np.full((len(names), HOURS), np.nan, np.float32) for f in FIELDS}
    with ThreadPoolExecutor(24) as pool:
        lists = pool.map(lambda pair: [x for x in folders(f"data/futures/um/monthly/klines/{pair[1]}/1h/") if x.endswith(".zip") and x[-11:-4] in months], pairs)
        jobs = [(k, key) for (k, _), keys in zip(pairs, lists) for key in keys]
        print(len(pairs), "contracts,", len(jobs), "files", flush=True)
        for n, ((k, _), found) in enumerate(zip(jobs, pool.map(lambda job: month(job[1]), jobs))):
            for c, f in enumerate(FIELDS, 1):
                values[f][k, found[:, 0].astype(int)] = found[:, c]
            if n % 2000 == 0:
                print(n, "files", flush=True)
    FOLDER.mkdir(exist_ok=True)
    np.save(FOLDER / "names.npy", np.array(names))
    for f, table in values.items():
        np.save(FOLDER / f"{f}.npy", table)
    known = np.isfinite(values["close"])
    print(f"{known.any(1).sum()} coins, {known.sum():,} coin-hours")


if __name__ == "__main__":
    main()
