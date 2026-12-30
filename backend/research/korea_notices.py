"""Does a coin fall after the largest exchange of Korea (Upbit) adds it, or warns about it? Plan and marks: docs/findings.md, "Notices of the Korean exchange".

Run from backend: python -m research.korea_notices load       notices of the exchange (public, one page a second) -> data/announcements/upbit.json
                  python -m research.korea_notices events     how many can be used, looks at no result
                  python -m research.korea_notices strength   would the test see a real effect? With random days instead of the real ones
                  python -m research.korea_notices run        the result, once
"""
import json
import re
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import httpx
import numpy as np

from research import panic
from research.hourly_futures import START

DATA = Path(__file__).parents[2] / "data"
NOTICES = DATA / "announcements" / "upbit.json"
MARKETS = {"KRW", "BTC", "USDT", "ETH", "IOS", "UPBIT", "OPEN", "API"}  # words in capital letters that are no coin here. Bitcoin and Ether are too big to be moved by a notice
SEALED = datetime(2025, 2, 11, tzinfo=timezone.utc)


def load() -> None:
    rows, page, pages = {}, 1, 1
    with httpx.Client(timeout=15, headers={"User-Agent": "research"}) as web:
        while page <= pages:
            data = web.get("https://api-manager.upbit.com/api/v1/announcements", params={"os": "web", "page": page, "per_page": 20, "category": "trade"}).raise_for_status().json()["data"]
            pages = data["total_pages"]
            rows |= {n["id"]: {k: n[k] for k in ("id", "listed_at", "first_listed_at", "title")} for n in data["notices"]}
            page += 1
            time.sleep(1)
        for n in rows.values():
            if kind(n["title"]) and not coins(n["title"]):  # "8 coins", their names are inside the notice
                body = web.get(f"https://api-manager.upbit.com/api/v1/announcements/{n['id']}", params={"os": "web"}).raise_for_status().json()["data"]["body"]
                n["inside"] = coins(" ".join(re.findall(r"\([A-Z0-9]{2,10}\)|[A-Z0-9]{2,10}/(?:KRW|BTC|USDT)", body)))
                time.sleep(1)
    NOTICES.parent.mkdir(exist_ok=True)
    NOTICES.write_text(json.dumps(sorted(rows.values(), key=lambda n: n["id"]), ensure_ascii=False, indent=0), encoding="utf-8")


def kind(title: str) -> str | None:
    """What the notice says, from its title alone. Every order of these lines matters."""
    if "종료" in title or "폐지" in title:
        return "removed"
    if "유의" in title:
        return None if any(w in title for w in ("해제", "연장", "유지", "촉구", "입출금")) else "warned"
    if any(w in title for w in ("변경 안내", "재개", "이벤트", "중단")) and not any(w in title for w in ("신규", "추가 ", "상장")):
        return None
    return "added" if any(w in title for w in ("신규 거래지원", "코인 추가", "자산 추가", "상장", "마켓 오픈", "암호화폐 추가")) else None


def coins(title: str) -> list[str]:
    return [w for w in dict.fromkeys(re.findall(r"(?<![A-Za-z0-9])[A-Z0-9]{2,10}(?![A-Za-z0-9])", title)) if w not in MARKETS and not w.isdigit()]


def events(known: set[str], quiet_days: int = 90) -> list[tuple[str, str, datetime, bool]]:
    """(what, coin, when, is it the won market). The same news about the same coin counts once in 90 days."""
    last, found = {}, []
    for n in sorted(json.loads(NOTICES.read_text(encoding="utf-8")), key=lambda n: n["first_listed_at"]):
        what, when = kind(n["title"]), datetime.fromisoformat(n["first_listed_at"]).astimezone(timezone.utc)
        for coin in (coins(n["title"]) or n.get("inside", [])) if what else []:
            if coin not in known or (before := last.get((what, coin))) and (when - before).days < quiet_days:
                continue
            last[what, coin] = when
            found.append((what, coin, when, "KRW" in n["title"] or "원화" in n["title"]))
    return found


HOURS = {"added, 3 days": ("added", 1, 72), "added, 30 days": ("added", 24, 720), "warned, 30 days": ("warned", 1, 720)}  # what, full hours of waiting after the notice, hours held
COST = 2 * (0.0015 + 0.0007)  # the coin and bitcoin, there and back
BEFORE = START * 24 + panic.BEGIN - panic.first_hour()  # hours since 1970 of the first column


def trades(w: panic.World, name: str) -> np.ndarray:
    """(coin, hour) of every bet against a coin. The hour is the one before the order, as in panic.paths. Only coins whose future can be traded then and is still there long enough to see an end."""
    what, wait, held = HOURS[name]
    index, out = {str(n).removesuffix("USDT").removeprefix("1000"): k for k, n in enumerate(w.names)}, []
    for kind_, coin, when, _ in events(set(index)):
        t = int(-(-when.timestamp() // 3600)) + wait - BEFORE - 1
        if kind_ == what and panic.first_hour() <= t < w.close.shape[1] - held - 1 and w.can[index[coin], t] and np.isfinite(w.open[index[coin], t + 1]):
            out.append((index[coin], t))
    return np.array(sorted(set(out), key=lambda x: x[1]), dtype=int).reshape(-1, 2)


def earned(w: panic.World, made: np.ndarray, held: int, lift: float = 0.0) -> np.ndarray:
    """What betting against each coin has earned at the end, bitcoin bought against it, after costs and the fees between buyers and sellers."""
    k, t, b = made[:, 0], made[:, 1], int(np.flatnonzero(w.names == "BTCUSDT")[0])
    fees = np.cumsum(np.repeat(w.fees, 24, axis=1) / 24, axis=1)  # by hour, from the first day of the daily table
    first = (START - panic.FIRST) * 24 + panic.BEGIN - panic.first_hour()
    paid = lambda coin: fees[coin, first + t + held] - fees[coin, first + t]
    change = lambda coin: w.close[coin, t + held] / w.open[coin, t + 1] - 1
    return change(b) - change(k) + paid(k) - paid(b) - COST + lift


if __name__ == "__main__":
    if sys.argv[1] == "load":
        load()
    elif sys.argv[1] == "events":
        w = panic.load()
        for name in HOURS:
            made = trades(w, name)
            year = ((made[:, 1] + BEFORE) // 24).astype("datetime64[D]").astype("datetime64[Y]").astype(int) + 1970
            print(name, len(made), "events on", len(np.unique((made[:, 1] + BEFORE) // 24)), "days", {int(y): int((year == y).sum()) for y in np.unique(year)})
