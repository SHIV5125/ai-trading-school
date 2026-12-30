"""Short sales of every US share and day, from FINRA's daily files (trades outside the exchanges, reported to its three desks). Free, no licence to republish.

Run from backend: python -m research.short_sales_data      downloads the end of February 2014 to 9 November 2017 into data/short_sales.npz, continues where it stopped
"""
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import httpx
import numpy as np

FOLDER = Path(__file__).parents[2] / "data" / "short_sales"
URL = "https://cdn.finra.org/equity/regsho/daily/{0}shvol{1}.txt"
DESKS = ("FNSQ", "FNYX", "FNRA")  # Nasdaq, New York, and FINRA's own desk (partly missing)
FIRST, LAST = "2014-02-24", "2017-11-09"


def fetch(client: httpx.Client, day: np.datetime64) -> dict[str, tuple[float, float]] | None:
    """Per share: sold short and traded in all, summed over the desks. None when the exchange was closed."""
    out: dict[str, list[float]] = {}
    for desk in DESKS:
        for wait in (1, 5, 20, None):
            try:
                r = client.get(URL.format(desk, str(day).replace("-", "")))
            except httpx.TransportError:
                r = None
            if r is not None and r.status_code in (200, 403, 404):
                break
            if wait is None:
                raise RuntimeError(f"{desk} {day}: no answer")
            time.sleep(wait)
        if r.status_code != 200:
            if desk == "FNSQ":
                return None
            continue
        for line in r.text.splitlines():
            part = line.split("|")
            if len(part) >= 5 and part[0].isdigit() and len(part[0]) == 8:
                row = out.setdefault(part[1], [0.0, 0.0])
                row[0] += float(part[2])
                row[1] += float(part[4])
    return out


def main() -> None:
    FOLDER.mkdir(exist_ok=True)
    days = [d for d in np.arange(np.datetime64(FIRST), np.datetime64(LAST) + 1) if np.is_busday(d) and not (FOLDER / f"{d}.npz").exists()]
    with httpx.Client(timeout=60, headers={"User-Agent": "python-research-client/1.0"}) as client, ThreadPoolExecutor(8) as pool:
        for n, (day, found) in enumerate(zip(days, pool.map(lambda d: fetch(client, d), days))):
            names = sorted(found or {})
            np.savez_compressed(FOLDER / f"{day}.npz", names=np.array(names, dtype="U12"), short=np.array([found[s][0] for s in names]), total=np.array([found[s][1] for s in names]))
            if n % 100 == 0:
                print(day, len(names), "shares", flush=True)
    print("all days are there")


if __name__ == "__main__":
    main()
