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
from datetime import datetime, timedelta, timezone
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


HOURS = {"added, 3 days": ("added", 1, 72), "added, 30 days": ("added", 24, 720), "warned, 30 days": ("warned", 1, 720),
         "bithumb, 3 days": ("bithumb", 1, 72), "coinbase, 3 days": ("coinbase", 1, 72)}  # what, full hours of waiting after the notice, hours held
NEEDED = {"bithumb, 3 days": 2.3, "coinbase, 3 days": 2.3}  # t. All others 3
COST = 2 * (0.0015 + 0.0007)  # the coin and bitcoin, there and back
BEFORE = START * 24 + panic.BEGIN - panic.first_hour()  # hours since 1970 of the first column


def first_trades(place: str, known: set[str]) -> list[tuple[str, str, datetime, bool]]:
    """The first hour of trading at another exchange (research/first_trades.py), known when it is over. Without coins that were just announced by Upbit, or for Coinbase have just begun at Bithumb: those are the same event."""
    begun = lambda name: {c: datetime.fromisoformat(at) + timedelta(hours=1) for c, at in json.loads((NOTICES.parent / f"{name}.json").read_text(encoding="utf-8")).items() if at and at != "earlier"}
    seen = [(coin, when) for what, coin, when, _ in events(known, quiet_days=0) if what == "added"] + (list(begun("bithumb").items()) if place == "coinbase" else [])
    same = lambda coin, when: any(c == coin and timedelta(days=-7) <= when - other <= timedelta(days=30) for c, other in seen)
    return [(place, coin, when, True) for coin, when in sorted(begun(place).items(), key=lambda x: x[1]) if coin in known and not same(coin, when)]


def trades(w: panic.World, name: str) -> np.ndarray:
    """(coin, hour) of every bet against a coin. The hour is the one before the order, as in panic.paths. Only coins whose future can be traded then and is still there long enough to see an end."""
    what, wait, held = HOURS[name]
    index, out = {str(n).removesuffix("USDT").removeprefix("1000"): k for k, n in enumerate(w.names)}, []
    for kind_, coin, when, _ in events(set(index)) if what in ("added", "warned") else first_trades(what, set(index)):
        t = int(-(-when.timestamp() // 3600)) + wait - BEFORE - 1
        if kind_ == what and panic.first_hour() <= t < w.close.shape[1] - held - 1 and w.can[index[coin], t] and np.isfinite(w.open[index[coin], t + 1]):
            out.append((index[coin], t))
    return np.array(sorted(set(out), key=lambda x: x[1]), dtype=int).reshape(-1, 2)


def paid(w: panic.World, coin: np.ndarray, hour: np.ndarray) -> np.ndarray:
    """Fees that buyers of the coin have paid until the beginning of this hour."""
    day, part = np.divmod(hour + BEFORE - panic.FIRST * 24, 24)
    until = np.concatenate([np.zeros((len(w.fees), 1)), np.cumsum(w.fees, axis=1)], axis=1)
    return until[coin, day] + w.fees[coin, np.minimum(day, w.fees.shape[1] - 1)] * part / 24


def earned(w: panic.World, made: np.ndarray, held: int, lift: float = 0.0) -> np.ndarray:
    """What betting against each coin has earned at the end, bitcoin bought against it, after costs and the fees between buyers and sellers."""
    k, t = made.T
    b = np.full(len(k), int(np.flatnonzero(w.names == "BTCUSDT")[0]))
    change, fees = (lambda coin: w.close[coin, t + held] / w.open[coin, t + 1] - 1), (lambda coin: paid(w, coin, t + held + 1) - paid(w, coin, t + 1))
    return change(b) - change(k) + fees(k) - fees(b) - COST + lift


def by_day(values: np.ndarray, made: np.ndarray) -> np.ndarray:
    """The events of one day count as one."""
    _, day = np.unique((made[:, 1] + BEFORE) // 24, return_inverse=True)
    return np.bincount(day, values) / np.bincount(day)


def t_of(values: np.ndarray) -> float:
    return float(values.mean() / values.std(ddof=1) * len(values) ** 0.5)


def others(w: panic.World, made: np.ndarray, luck: np.random.Generator, new_hours: tuple[int, int] | None = None) -> np.ndarray:
    """The same hours (or others chosen by luck), but coins chosen by luck among those that can be traded then."""
    out, bitcoin = made.copy(), w.names == "BTCUSDT"
    for n in range(len(out)):
        if new_hours:
            out[n, 1] = luck.integers(*new_hours)
        out[n, 0] = luck.choice(np.flatnonzero(w.can[:, out[n, 1]] & np.isfinite(w.open[:, out[n, 1] + 1]) & ~bitcoin))
    return out


def judge(w: panic.World, made: np.ndarray, held: int, luck: np.random.Generator, lift: float = 0.0, blind: np.ndarray | None = None, needed: float = 3.0) -> tuple[dict[str, bool], dict]:
    values = earned(w, made, held, lift)
    days, late = by_day(values, made), (made[:, 1] + BEFORE) // 24 >= int(np.datetime64("2023-01-01", "D").astype(int))
    blind = np.array([by_day(earned(w, m := others(w, made, luck), held), m).mean() for _ in range(500)]) if blind is None else blind
    marks = {"t": t_of(days) > needed, "better than 95% of blind sellers": days.mean() > np.quantile(blind, 0.95), "before 2023": values[~late].mean() > 0, "from 2023": values[late].mean() > 0,
             "without the best five": np.sort(values)[:-5].mean() > 0}
    return marks, {"events": len(made), "days": len(days), "each": days.mean(), "t": t_of(days), "before": values[~late].mean(), "from": values[late].mean(), "without": np.sort(values)[:-5].mean(),
                   "worst": values.min(), "won": (values > 0).mean(), "blind": blind.mean(), "blind 95%": np.quantile(blind, 0.95), "beaten": (blind < days.mean()).mean()}


def strength(w: panic.World, name: str, made: np.ndarray, times: int = 200, lifts: tuple = (0.0, 0.05, 0.10)) -> None:
    held, luck, end = HOURS[name][2], np.random.default_rng(5), w.close.shape[1] - HOURS[name][2] - 2
    first = [others(w, made, luck, (panic.first_hour(), end)) for _ in range(times)]
    values = [earned(w, m, held) for m in first]
    usual = np.array([by_day(v, m).mean() for v, m in zip(values, first)])  # blind sellers at any time
    for lift in lifts:
        seen = [all(judge(w, m, held, luck, lift - usual.mean(), blind=usual - usual.mean(), needed=NEEDED.get(name, 3.0))[0].values()) for m in first]
        print(f"{name}: made-up gain {lift:.0%} is seen in {np.mean(seen):.0%} of {times}", flush=True)


if __name__ == "__main__":
    if sys.argv[1] == "load":
        load()
        raise SystemExit
    world = panic.load()
    for what in sys.argv[2:] or HOURS:  # the names of single bets, when others are too weak to be looked at
        bets = trades(world, what)
        if sys.argv[1] == "events":
            years = ((bets[:, 1] + BEFORE) // 24).astype("datetime64[D]").astype("datetime64[Y]").astype(int) + 1970
            print(what, len(bets), "events on", len(np.unique((bets[:, 1] + BEFORE) // 24)), "days", {int(y): int((years == y).sum()) for y in np.unique(years)})
        elif sys.argv[1] == "strength":
            strength(world, what, bets)
        elif sys.argv[1] == "run":
            passed, numbers = judge(world, bets, HOURS[what][2], np.random.default_rng(7), needed=NEEDED.get(what, 3.0))
            print(what, "PASS" if all(passed.values()) else "FAIL", {k: round(float(v), 4) for k, v in numbers.items()}, [k for k, ok in passed.items() if not ok])
