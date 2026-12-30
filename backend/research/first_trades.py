"""The first hour in which each coin was traded at Bithumb (against won) and at Coinbase (against dollars), from their official, public price interfaces.
Only times are kept, no prices, and nothing from the sealed exam days (11 February 2025 on). Plan: docs/findings.md, "The same rule on two other exchanges".

Run from backend: python -m research.first_trades bithumb|coinbase      -> data/announcements/NAME.json, coin -> first hour (UTC), or "earlier" when it was traded there before 2021
"""
import json
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone

import httpx

from research.korea_notices import NOTICES, SEALED

BEGIN, DAY = datetime(2021, 1, 1, tzinfo=timezone.utc), timedelta(days=1)
PACE = {"bithumb": 0.1, "coinbase": 0.15}  # seconds between two questions
_turn, _next = threading.Lock(), [0.0]


def ask(web: httpx.Client, url: str, pace: float, **params) -> list:
    for attempt in range(6):
        with _turn:
            time.sleep(max(0.0, _next[0] - time.monotonic()))
            _next[0] = time.monotonic() + pace
        try:
            reply = web.get(url, params=params)
        except httpx.TransportError:
            reply = None
        if reply is not None and reply.status_code in (200, 404):
            found = reply.json()
            if isinstance(found, list):
                return found
            if reply.status_code == 404 or found.get("error", {}).get("name") == 404:  # no such coin there
                return []
        time.sleep(2 * (attempt + 1))
    raise RuntimeError(f"no answer: {url} {params}")


def hours_of_bithumb(web, market: str, begin: datetime, end: datetime, unit: str) -> list[datetime]:
    size = {"days": DAY, "minutes/60": DAY / 24}[unit]
    found = ask(web, f"https://api.bithumb.com/v1/candles/{unit}", PACE["bithumb"], market=market, count=min(200, round((end - begin) / size)), to=(end + DAY * 9 / 24).strftime("%Y-%m-%d %H:%M:%S"))  # it reads this time as Korean time
    return sorted(t for c in found if begin <= (t := datetime.fromisoformat(c["candle_date_time_utc"]).replace(tzinfo=timezone.utc)) < end)


def hours_of_coinbase(web, market: str, begin: datetime, end: datetime, unit: str) -> list[datetime]:
    found = ask(web, f"https://api.exchange.coinbase.com/products/{market}/candles", PACE["coinbase"], granularity={"days": 86400, "minutes/60": 3600}[unit], start=begin.isoformat(), end=end.isoformat())
    return sorted(t for c in found if begin <= (t := datetime.fromtimestamp(c[0], timezone.utc)) < end)


def first(web, hours, market: str) -> str | None:
    if hours(web, market, BEGIN - 190 * DAY, BEGIN, "days"):
        return "earlier"
    at = BEGIN
    while at < SEALED:
        end = min(at + 190 * DAY, SEALED)
        if days := hours(web, market, at, end, "days"):
            exact = hours(web, market, days[0] - DAY, days[0] + 2 * DAY, "minutes/60")
            return exact[0].isoformat() if exact else None
        at = end
    return None  # only traded in the exam days, or never


def main(name: str) -> None:
    with httpx.Client(timeout=20, headers={"User-Agent": "research"}) as web:
        if name == "bithumb":
            markets = {m["market"].removeprefix("KRW-"): m["market"] for m in ask(web, "https://api.bithumb.com/v1/market/all", 0.1) if m["market"].startswith("KRW-")}
        else:
            markets = {m["base_currency"]: m["id"] for m in ask(web, "https://api.exchange.coinbase.com/products", 0.1) if m["quote_currency"] == "USD"}
        hours = {"bithumb": hours_of_bithumb, "coinbase": hours_of_coinbase}[name]
        with ThreadPoolExecutor(6) as pool:
            found = dict(zip(markets, pool.map(lambda market: first(web, hours, market), markets.values())))
    (NOTICES.parent / f"{name}.json").write_text(json.dumps(found, indent=0), encoding="utf-8")
    exact = [v for v in found.values() if v and v != "earlier"]
    print(name, len(markets), "coins,", sum(v == "earlier" for v in found.values()), "earlier,", len(exact), "with a first hour,", {y: sum(v.startswith(str(y)) for v in exact) for y in range(2021, 2026)})


if __name__ == "__main__":
    main(sys.argv[1])
