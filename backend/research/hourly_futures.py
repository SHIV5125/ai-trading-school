"""Hourly futures candles of every coin in data/daily_futures.npz, ended contracts included. Free, needs no database.

Run from backend: python -m research.hourly_futures --fill      loads days that are missing in the monthly files from the daily ones
Run from backend: python -m research.hourly_futures      downloads to data/hourly/ (open, low, close, dollars: coins x hours), stops before the exam period
"""
from concurrent.futures import ThreadPoolExecutor

import sys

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


def fill() -> None:
    """The monthly files lack 26 to 28 February and 1 and 2 April 2022 for a third of the coins. Only whole missing days between known ones are filled."""
    names, tables = np.load(FOLDER / "names.npy"), {f: np.load(FOLDER / f"{f}.npy", mmap_mode="r+") for f in FIELDS}
    known = np.isfinite(tables["close"]).reshape(len(names), -1, 24).any(2)
    seen = np.maximum.accumulate(known, 1) & np.maximum.accumulate(known[:, ::-1], 1)[:, ::-1]
    holes = [(k, d) for k, d in zip(*np.nonzero(seen & ~known))]
    days = np.bincount([d for _, d in holes], minlength=known.shape[1])
    wide = [(k, d) for k, d in holes if days[d] >= 10]  # a hole of one coin alone is a break in trading
    print(len(holes), "missing days inside,", len(wide), "of them on", {str(np.datetime64(START + int(d), "D")): int(days[d]) for d in np.flatnonzero(days >= 10)}, flush=True)

    def one(hole):
        k, d = hole
        for p in PREFIXES:
            key = f"data/futures/um/daily/klines/{p}{names[k]}/1h/{p}{names[k]}-1h-{np.datetime64(START + int(d), 'D')}.zip"
            if folders(key):
                return k, month(key)
        return k, np.empty((0, 5))

    with ThreadPoolExecutor(24) as pool:
        done = [(k, x) for k, x in pool.map(one, wide) if len(x)]
    for k, x in done:
        for c, f in enumerate(FIELDS, 1):
            tables[f][k, x[:, 0].astype(int)] = x[:, c]
    for t in tables.values():
        t.flush()
    print(len(done), "days filled")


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
    fill() if sys.argv[1:] == ["--fill"] else main()
