"""Daily candles of every coin Binance ever traded against USDT, also those that died. Free, needs no database.

Run from backend: python -m research.all_coins        downloads to data/daily_all.npz, stops before the exam period
"""
import csv
import io
import re
import time
import zipfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import httpx
import numpy as np

from app.market_data.binance import BASE_URL
from research.toolkit import DAYS, FIRST, STOP

FILE = Path(__file__).parents[2] / "data" / "daily_all.npz"
LIST, FILES = "https://s3-ap-northeast-1.amazonaws.com/data.binance.vision", "https://data.binance.vision"
FIELDS = {"open": 1, "high": 2, "low": 3, "close": 4, "dollars": 7, "trades": 8, "bought": 10}  # bought = dollars of aggressive buying
BORROWED = (("UP", "DOWN"), ("DOWN", "UP"), ("BULL", "BEAR"), ("BEAR", "BULL"))  # tokens with built-in borrowing always come in pairs
STABLE = {"USDC", "TUSD", "BUSD", "USDP", "PAX", "FDUSD", "DAI", "USDS", "USDSB", "SUSD", "UST", "USTC", "AEUR", "EUR", "EURI", "GBP", "AUD", "XUSD", "USD1", "USDE", "BFUSD", "RLUSD", "PAXG", "XAUT", "WBTC", "WBETH", "BNSOL"}
client = httpx.Client(timeout=60, follow_redirects=True)


def fetch(url: str, **params) -> httpx.Response:
    for attempt in range(6):
        try:
            answer = client.get(url, params=params)
            if answer.status_code in (400, 404):
                return answer
            return answer.raise_for_status()
        except httpx.HTTPError:
            time.sleep(2 * 2**attempt)
    raise SystemExit(f"could not download {url}")


def folders(prefix: str) -> list[str]:
    """Names of everything in one folder of the archive."""
    names, marker = [], ""
    while True:
        text = fetch(LIST, prefix=prefix, delimiter="/", marker=marker).text
        found = re.findall(r"<Prefix>([^<]+)</Prefix>", text)[1:] or re.findall(r"<Key>([^<]+)</Key>", text)
        names += found
        if "<IsTruncated>true" not in text or not found:
            return names
        marker = found[-1]


def symbols() -> list[str]:
    names = {n.rstrip("/").split("/")[-1] for n in folders("data/spot/monthly/klines/")}
    return sorted(n for n in names if n.endswith("USDT") and n.isascii() and not borrowed(n, names) and n[:-4] not in STABLE)


def borrowed(name: str, names: set[str]) -> bool:
    """BTCUP is one, because BTCDOWN exists. JUP is a coin."""
    coin = name[:-4]
    return any(coin.endswith(a) and coin[: -len(a)] + b + "USDT" in names for a, b in BORROWED)


def candles(symbol: str) -> list[list]:
    """From the exchange itself, or from its archive when it no longer knows the coin."""
    rows, start = [], FIRST
    while start < STOP:
        answer = fetch(f"{BASE_URL}/api/v3/klines", symbol=symbol, interval="1d", startTime=start * 86_400_000, endTime=STOP * 86_400_000 - 1, limit=1000)
        if answer.status_code == 400:
            return archive(symbol)
        new = answer.json()
        if not new:
            break
        rows += new
        start = new[-1][0] // 86_400_000 + 1
    return rows


def archive(symbol: str) -> list[list]:
    rows = []
    for key in folders(f"data/spot/monthly/klines/{symbol}/1d/"):
        if key.endswith(".zip"):
            with zipfile.ZipFile(io.BytesIO(fetch(f"{FILES}/{key}").content)) as z:
                rows += [r for r in csv.reader(io.TextIOWrapper(z.open(z.namelist()[0]))) if r[0].isdigit()]
    for r in rows:
        r[0] = int(r[0]) // (1000 if len(str(r[0])) > 13 else 1)  # newer files count in millionths of a second
    return rows


def main() -> None:
    names = symbols()
    table = {f: np.full((len(names), DAYS), np.nan, dtype=np.float64) for f in FIELDS}
    with ThreadPoolExecutor(6) as pool:
        for k, rows in enumerate(pool.map(candles, names)):
            for r in rows:
                day = int(r[0]) // 86_400_000 - FIRST
                if 0 <= day < DAYS and float(r[7]) > 0:  # a day without any trade is not a price
                    for f, place in FIELDS.items():
                        table[f][k, day] = float(r[place])
            if k % 100 == 0:
                print(k, "of", len(names), flush=True)
    np.savez_compressed(FILE, names=np.array(names), **table)
    known = np.isfinite(table["close"])
    print(f"{known.any(1).sum()} coins, {known.sum():,} coin-days, {np.sum(known.any(1) & ~known[:, -1])} stopped trading before {np.datetime64(STOP, 'D')}")


if __name__ == "__main__":
    main()
