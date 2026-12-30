"""The same coin on two exchanges: bet on it where the futures fee is low, against it where it is high. Plan and marks: docs/findings.md, "The same coin on two exchanges, different fees".

Run from backend: python -m research.two_exchanges --download | --data | --check | (nothing: stage 1)
Needs data/daily_all.npz, data/daily_futures.npz and data/french, like research/all_fees.py, whose trader is used unchanged. Bybit's public interface, no key.
"""
import re
import sys
import time
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor
from functools import lru_cache

import httpx
import numpy as np

from research import all_coins, all_fees, all_futures
from research.toolkit import DAYS, FIRST, STOP

FILE = all_coins.FILE.with_name("daily_bybit.npz")
API, DAY, END = "https://api.bybit.com/v5/market/", 86_400_000, "2025-02-10"
PLACES = 2 * all_fees.MOST


def coin_of(contract: str) -> str:
    """1000PEPEUSDT and SHIB1000USDT are contracts on 1000 pieces."""
    return re.sub(r"^(?:10{3,}|1M)(?=[A-Z])|(?<=[A-Z])10{3,}$", "", contract.removesuffix("USDT")) + "USDT"


def get(web: httpx.Client, path: str, **asked) -> dict:
    for attempt in range(5):
        try:
            found = web.get(API + path, params={"category": "linear", **asked}).raise_for_status().json()
            if found["retCode"] == 0:
                return found["result"]
        except (httpx.HTTPError, ValueError):
            pass
        time.sleep(2.0**attempt)
    raise RuntimeError(f"no answer: {path} {asked}")


def contracts(web: httpx.Client) -> list[str]:
    names = set()
    for status in ("Trading", "Closed"):
        page = ""
        while True:
            found = get(web, "instruments-info", status=status, limit=1000, **({"cursor": page} if page else {}))
            names |= {c["symbol"] for c in found["list"] if c["contractType"] == "LinearPerpetual" and c["quoteCoin"] == "USDT"}
            page = found.get("nextPageCursor")
            if not page:
                break
    return sorted(names)


def one(web: httpx.Client, contract: str) -> np.ndarray:
    """Open, high, close, dollars and fees of every day before the exam period."""
    out, end = np.full((5, DAYS), np.nan), STOP * DAY - 1
    while True:
        rows = get(web, "kline", symbol=contract, interval="D", start=FIRST * DAY, end=end, limit=1000)["list"]
        for r in rows:
            if float(r[6]) > 0:
                out[:4, int(r[0]) // DAY - FIRST] = float(r[1]), float(r[2]), float(r[4]), float(r[6])
        if len(rows) < 1000:
            break
        end = int(rows[-1][0]) - 1
    end = STOP * DAY + 60_000 - 1
    while True:
        rows = get(web, "funding/history", symbol=contract, endTime=end, limit=200)["list"]
        for r in rows:
            day = all_futures.fee_day(int(r["fundingRateTimestamp"]))
            if 0 <= day < DAYS:
                out[4, day] = np.nan_to_num(out[4, day]) + float(r["fundingRate"])
        if len(rows) < 200:
            return out
        end = int(rows[-1]["fundingRateTimestamp"]) - 1


def download() -> None:
    ours = np.load(all_coins.FILE)["names"].tolist()
    table, chosen = np.full((5, len(ours), DAYS), np.nan), {}
    with httpx.Client(timeout=30) as web, ThreadPoolExecutor(8) as pool:
        wanted = [c for c in contracts(web) if coin_of(c) in set(ours)]
        print(len(wanted), "contracts", flush=True)
        for n, (contract, found) in enumerate(zip(wanted, pool.map(lambda c: one(web, c), wanted))):
            k = ours.index(coin_of(contract))
            if np.isfinite(found[2]).sum() > np.isfinite(table[2, k]).sum():  # two contracts of one coin: the longer one
                table[:, k], chosen[ours[k]] = found, contract
            if n % 50 == 0:
                print(n, "done", flush=True)
    np.savez_compressed(FILE, names=np.array(ours), contracts=np.array([chosen.get(n, "") for n in ours]), **dict(zip(("open", "high", "close", "dollars", "fees"), table)))
    print(len(chosen), "coins,", f"{np.isfinite(table[2]).sum():,}", "coin-days")


def other_coins(ours: np.ndarray, theirs: np.ndarray) -> np.ndarray:
    """Same name, but the prices do not agree, also not when one contract is on 1000 pieces."""
    both = np.isfinite(ours) & np.isfinite(theirs)
    out = np.zeros(len(ours), bool)
    for k in np.flatnonzero(both.any(1)):
        level = np.log10(theirs[k, both[k]] / ours[k, both[k]])
        out[k] = np.median(np.abs(level - np.round(np.median(level)))) > 0.02
    return out


def load() -> all_fees.Prices:
    """Every coin twice: first bet on it at Binance and against it at Bybit, then the other way round. The bet on it takes the place of owning it."""
    s, f, y = (dict(np.load(x)) for x in (all_coins.FILE, all_futures.FILE, FILE))
    assert (s["names"] == f["names"]).all() and (s["names"] == y["names"]).all()
    different = other_coins(f["close"], y["close"])
    for values in ("open", "high", "close", "dollars", "fees"):
        y[values][different] = np.nan
    trading = np.fmin(np.nan_to_num(s["dollars"]), np.nan_to_num(y["dollars"]))
    known = np.isfinite(f["open"]) & np.isfinite(y["open"])
    top_here, top_there = np.nan_to_num(s["high"] / s["open"], nan=1.0), y["high"] / y["open"]
    sides = lambda a, b: np.where(np.concatenate([known, known]), np.concatenate([a, b]), np.nan)
    return all_fees.Prices(np.concatenate([[f"{n} against it at {e}" for n in s["names"]] for e in ("Bybit", "Binance")]), sides(f["open"], y["open"]), sides(f["open"] * top_there, y["open"] * top_here),
                           sides(f["close"], y["close"]), sides(y["open"], f["open"]), sides(y["close"], f["close"]), sides(y["fees"] - f["fees"], f["fees"] - y["fees"]), np.concatenate([trading, trading]))


def begin(may: np.ndarray) -> int:
    """First day of the first month in which enough coins can be started on the middle day. Uses counts only."""
    coins, months = may[: len(may) // 2].sum(0), np.array([str(np.datetime64(FIRST + t, "D"))[:7] for t in range(DAYS)])
    for month in np.unique(months):
        if np.median(coins[months == month]) >= PLACES:
            return int(np.flatnonzero(months == month)[0])
    raise SystemExit("never enough coins")


def planted(p: all_fees.Prices, usual: np.ndarray, may: np.ndarray, a: int, b: int, extra: float) -> tuple[list[float], list[float]]:
    """Blind choices without any fees: what they earn a year, and the t they would have with a steady income of `extra` a year above bills on top."""
    free, rng, ends, ts = all_fees.Prices(**{**p.__dict__, "fee": np.zeros(p.fee.shape)}), np.random.default_rng(3), [], []
    for _ in range(40):
        path = all_fees.trade(free, np.where(np.isfinite(p.future), usual[rng.permutation(len(usual))], np.nan), may, a, b)["path"]
        ends.append(path[-1] ** (365.25 / (b - a)) - 1)
        months = all_fees.by(path, a, 7)[1]
        ts.append(all_fees.strength(months - months.mean() + extra / 12))
    return ends, ts


@lru_cache(1)
def loaded() -> tuple:
    p = load()
    return p, *all_fees.signal(p)


def blind(job: tuple[int, int, int]) -> float:
    return all_fees.blind(*loaded(), *job)


def judge(p: all_fees.Prices, a: int, b: int) -> tuple[dict, str]:
    alone = all_fees.blind
    with ProcessPoolExecutor(4) as pool:  # one after another the blind choosers take many minutes
        luck = list(pool.map(blind, [(a, b, n) for n in range(all_fees.GUESSERS)], chunksize=10))
    all_fees.blind = lambda p, usual, may, a, b, number: luck[number]
    marks, text = all_fees.judge(p, a, b)
    all_fees.blind = alone
    path = all_fees.trade(p, *all_fees.signal(p), a, b)["path"]
    interest, (year, grown), names = all_fees.bills(), all_fees.by(path, a, 4), all_fees.by(path, a, 7)[0]
    beat = [g > np.prod([1 + interest[f"{y}-{m:02}"] for m in range(1, 13)]) - 1 for y, g in zip(year, grown) if f"{y}-01" in names and f"{y}-12" in names]
    marks["years"] = min(grown) > 0 and sum(beat) >= len(beat) - 1
    return marks, text


def main(option: str) -> None:
    if option == "--download":
        return download()
    p, b = load(), all_fees.number_of(END)
    usual, may = all_fees.signal(p)
    a, half = begin(may), len(may) // 2
    print("start", np.datetime64(FIRST + a, "D"))
    if option == "--data":  # counts only, no profits
        for year in range(2021, 2025):
            d = slice(all_fees.number_of(f"{year}-01-01"), all_fees.number_of(f"{year}-12-31"))
            print(year, "coins that may be started, middle day", int(np.median(may[:half, d].sum(0))), "| difference above 10% a year", int(np.median((may & (usual > all_fees.IN))[:, d].sum(0))))
        gap = np.abs((p.spot[:half, 1:] / p.spot[:half, :-1]) / (p.future[:half, 1:] / p.future[:half, :-1]) - 1)[:, a : b - 1]
        odd = np.argwhere((gap > 0.10) & may[:half, a : b - 1])
        print(f"days on which the two moved more than 10% apart: {len(odd)} of {may[:half, a:b].sum()}: " + ", ".join(f"{p.names[k].split()[0]} {np.datetime64(FIRST + a + int(t), 'D')} {gap[k, t]:.0%}" for k, t in odd[:20]))
        fee = p.fee[:half, a:b][may[:half, a:b]]
        print("fees missing on tradable days", f"{np.isnan(fee).mean():.2%}", "| largest difference of one day", f"{np.nanmax(np.abs(fee)):.1%}")
        y, f = np.load(FILE), np.load(all_futures.FILE)
        print("same name, other coin:", ", ".join(y["names"][other_coins(f["close"], y["close"])]))
    elif option == "--check":
        ends, ts = planted(p, usual, may, a, b, 0.05)
        print(f"no fees paid, blind choice: {np.mean(ends):+.1%} a year (from {min(ends):+.1%} to {max(ends):+.1%}), should be a small loss")
        print(f"a steady income 5 points above bills is seen (t above 3) in {np.mean(np.array(ts) > 3):.0%} of 40 cases, needed 80%")
    else:
        marks, text = judge(p, a, b)
        print(f"STAGE 1: {text}\n  {'PASS' if all(marks.values()) else 'FAIL'} { {k: bool(v) for k, v in marks.items()} }")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "")
