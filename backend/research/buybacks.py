"""Company buybacks in India, the part reserved for small shareholders. Plan and marks: docs/findings.md, "Company buybacks".

Run from backend: python -m research.buybacks --data | --check | (nothing: stage 1)
Pages of chittorgarh.com in data/buybacks/pages (private research, never republish), official closing announcements in data/buybacks/official.csv, prices in data/shares_nse.
"""
import csv
import html
import re
import sys
from pathlib import Path
from typing import NamedTuple

import numpy as np

from research.shares_factory import STOP, Shares, load

PAGES = Path(__file__).parents[2] / "data" / "buybacks" / "pages"
OFFICIAL = PAGES.with_name("official.csv")
MONEY, LIMIT, COST, FIXED = 180_000, 200_000, 0.0025, 50
BUY_BEFORE, SELL_AFTER, UNKNOWN_END, STAGE1 = 3, 2, 30, "2017-01-01"
CLOSED_TO_SETTLED = np.timedelta64(9, "D")  # , the middle of 149 offers with both dates
RENAMED = {"SQSBFSI": "EXPLEOSOL", "IBVENTURES": "DHANI", "MAJESCO": "AURUM"}  # load() keeps the whole history under the new name
DATE = r"(?:[A-Z][a-z]{2}, )?([A-Z][a-z]{2})[a-z]* (\d{1,2}), (\d{4})"
MONTHS = "JanFebMarAprMayJunJulAugSepOctNovDec"


class Offer(NamedTuple):
    company: str
    symbol: str
    tender: bool
    record: np.datetime64
    settled: np.datetime64  # NaT when unknown
    price: float
    sure: float  # part of every small holder's shares that is bought in any case
    published: float  # part that was bought in the end, NaN when unknown
    closed: np.datetime64 = np.datetime64("NaT", "D")  # last day to offer shares


def day(found) -> np.datetime64:
    return np.datetime64(f"{found[3]}-{MONTHS.index(found[1]) // 3 + 1:02}-{int(found[2]):02}") if found else np.datetime64("NaT", "D")


def read(page: str) -> Offer:
    data = page.replace('\\"', '"')
    text = re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", re.sub(r"(?s)<(script|style).*?</\1>", " ", page))))
    field = lambda name: (re.findall(rf'"{name}":"?([^",}}]*)', data) or [""])[0].strip()
    after = lambda label: day(re.search(label + " " + DATE, text))
    record = after("Record Date")
    price = re.search(r"Buyback Price ₹ ?([\d,.]+) per share", text)
    ratio = re.search(r"Reserved Category for Small Shareholders:? ([\d,.]+) (?:Fully paid-up )?Equity Shares? (?:out of|for) every ([\d,.]+)", text, re.I)
    number = lambda t: float(t.replace(",", "").rstrip("."))
    settled = [d for d in (after("Last Date for settle?ment of bids"), after("Finalisation of Buyback Acceptance")) if not np.isnat(d)]
    published = np.nan
    for month, d, y, part in re.findall(r"([A-Z][a-z]{2}) (\d{1,2}), (\d{4}) (?:[\d.]+%|NA|-) Rs [\d,.]+ Rs [\d,.]+ Cr (NA|[\d.]+%)", text):
        opened = day((None, month, d, y))
        if part != "NA" and not np.isnat(record) and 0 <= (opened - record).astype(int) <= 45:  # the history names the day on which the offer opened
            published = float(part[:-1]) / 100
    return Offer(field("company_name"), field("nse_symbol"), field("type_of_buyback").startswith("tender"), record, max(settled) if settled else np.datetime64("NaT", "D"),
                 number(price[1]) if price else np.nan, min(1.0, number(ratio[1]) / number(ratio[2])) if ratio else np.nan, published)


def official(rows: list[dict]) -> list[Offer]:
    """The table made from the closing announcements at SEBI."""
    number = lambda t: float(t) if t.strip() else np.nan
    date = lambda t: np.datetime64(t.strip()[:10], "D") if t.strip() else np.datetime64("NaT", "D")
    return [Offer(r["company"], r["nse_symbol"].strip(), True, date(r["record_date"]), date(r["settled"]), number(r["price"]), number(r["sure"]), number(r["acceptance_small"]), date(r["closed"])) for r in rows if r["record_date"].strip()]


def join(pages: list[Offer], papers: list[Offer]) -> list[Offer]:
    """One row per offer: what the official papers say, and what only the page knows."""
    short = lambda o: re.sub(r"[^a-z]", "", re.sub(r"\b(limited|ltd|the|india)\b", "", o.company.lower()))[:8]
    out, left = [], list(pages)
    for o in papers:
        twin = next((p for p in left if abs((p.record - o.record).astype(int)) <= 10 and (p.symbol and p.symbol == o.symbol or short(p) == short(o))), None)
        if twin:
            left.remove(twin)
            better = lambda a, b: b if (np.isnat(a) if isinstance(a, np.datetime64) else np.isnan(a)) else a
            o = o._replace(symbol=o.symbol or twin.symbol, settled=better(o.settled, twin.settled), price=better(o.price, twin.price), sure=better(o.sure, twin.sure), published=better(o.published, twin.published))
        out.append(o)
    return out + left


def offers() -> list[Offer]:
    found = [read(f.read_text(encoding="utf-8")) for f in PAGES.glob("*.html")]
    found = [o for o in found if o.tender and not np.isnat(o.record)]
    if OFFICIAL.exists():
        with OFFICIAL.open(encoding="utf-8-sig", newline="") as f:
            found = join(found, official(list(csv.DictReader(f))))
    found = [o._replace(settled=o.closed + CLOSED_TO_SETTLED) if np.isnat(o.settled) else o for o in found]  # stays unknown when both are
    return sorted(found, key=lambda o: o.record)


class Case(NamedTuple):
    offer: Offer
    bought: int  # days, as numbers of the price table
    sold: int
    row: int


def cases(s: Shares, all_offers: list[Offer], start: str = STAGE1) -> tuple[list[Case], dict[str, int]]:
    """Offers that can be traded from the first to the last step inside the price table."""
    row, out, lost = {n: k for k, n in enumerate(s.names.tolist())}, [], {"no price table": 0, "not finished before the end": 0, "price unknown": 0, "no trading on the day to buy": 0}
    for o in all_offers:
        if o.record < np.datetime64(start):
            continue
        k, at = row.get(RENAMED.get(o.symbol, o.symbol)), int(np.searchsorted(s.days, o.record))
        if k is None:
            lost["no price table"] += o.record < s.days[-1]
            continue
        waiting = 0 if np.isnat(o.settled) else (o.settled - o.record).astype(int)  # a typo on the page counts as unknown
        last = at + UNKNOWN_END if not 5 <= waiting <= 200 else int(np.searchsorted(s.days, o.settled, side="right")) - 1 + SELL_AFTER
        if at - BUY_BEFORE < 0 or last >= len(s.days):
            lost["not finished before the end"] += 1
        elif not (np.isfinite(s.close[k, at - BUY_BEFORE]) and np.isfinite(o.price)):
            lost["price unknown"] += 1
        elif not s.rupees[k, at - BUY_BEFORE] > 0:  # nobody sold a share that day, so nobody could buy one
            lost["no trading on the day to buy"] += 1
        else:
            traded = np.flatnonzero(s.rupees[k, last:] > 0)  # sold on the first day with trading, else at the last known price
            out.append(Case(o, at - BUY_BEFORE, last + int(traded[0]) if len(traded) else last, k))
    return out, lost


def market(s: Shares) -> np.ndarray:
    """Value of the average company with enough trading, day by day."""
    change = s.close[:, 1:] / s.close[:, :-1] - 1
    rich = np.nan_to_num(s.rupees[:, :-1]) > 1e7
    daily = np.array([np.nanmean(np.where(rich[:, t], np.clip(change[:, t], -0.5, 0.5), np.nan)) for t in range(change.shape[1])])
    return np.r_[1.0, np.cumprod(1 + daily)]


def earned(s: Shares, c: Case, index: np.ndarray, part: str = "best known", moved: np.ndarray | None = None) -> tuple[float, float]:
    """Rupees earned by one offer, and by the same money in the average company."""
    price = lambda t: s.close[c.row, t] if moved is None else moved[c.row, t]
    bought, record = s.price[c.row, c.bought], c.bought + BUY_BEFORE
    shares = int(MONEY // bought)
    if shares == 0:
        return 0.0, 0.0
    sure = np.nan_to_num(c.offer.sure)
    taken = {"best known": sure if np.isnan(c.offer.published) else max(sure, c.offer.published), "careful": sure if sure > 0 else np.nan_to_num(c.offer.published) / 2, "nothing": 0.0}[part]
    if shares * bought * price(record) / price(c.bought) > LIMIT:  # no small holder any more
        taken = 0.0
    given = int(shares * taken + 1e-9)
    known = c.sold
    while not np.isfinite(price(known)):  # no longer listed: the last known price
        known -= 1
    back = (shares - given) * bought * price(known) / price(c.bought)
    spent = shares * bought
    return given * c.offer.price + back - spent - COST * (spent + given * c.offer.price + back) - FIXED, spent * (index[c.sold] / index[c.bought] - 1)


def by_month(days: np.ndarray, values: np.ndarray) -> float:
    """t of the total, counted by month, so that offers of the same weeks count together."""
    month = days.astype("datetime64[M]").astype(int)
    sums = np.array([values[month == m].sum() for m in np.unique(month)])
    return float(sums.mean() / sums.std(ddof=1) * len(sums) ** 0.5)


def judge(s: Shares, found: list[Case], index: np.ndarray, least_t: float = 3.0, moved: np.ndarray | None = None) -> tuple[dict[str, bool], str]:
    days = np.array([c.offer.record for c in found])
    mine, same = np.array([earned(s, c, index, moved=moved) for c in found]).T
    careful = np.array([earned(s, c, index, "careful", moved)[0] for c in found])
    nothing = np.array([earned(s, c, index, "nothing", moved)[0] for c in found])
    year = days.astype("datetime64[Y]").astype(int) + 1970
    yearly = {int(y): mine[year == y].sum() for y in np.unique(year)}
    left = mine - np.cov(mine, same)[0, 1] / same.var(ddof=1) * same  # without the market's share in it
    t, over = by_month(days, mine), by_month(days, left)
    marks = {"t": t > least_t, "without the market": over > 2, "years": np.mean([v > 0 for v in yearly.values()]) >= 0.75, "without the best five": np.sort(mine)[:-5].sum() > 0, "careful": careful.sum() > 0}
    text = (f"{len(mine)} offers, {mine.mean():+,.0f} rupees each (t {t:+.2f}), {mine.mean() / MONEY:+.2%} of the money, {np.mean(mine > 0):.0%} with a profit, worst {mine.min():+,.0f}, best {mine.max():+,.0f}\n"
            f"  left without the market's share {left.mean():+,.0f} each (t {over:+.2f}), the same money in the average company {same.mean():+,.0f}, without the best five {np.sort(mine)[:-5].mean():+,.0f}, careful {careful.mean():+,.0f}, if nothing were accepted {nothing.mean():+,.0f}\n"
            "  years: " + ", ".join(f"{y} {v:+,.0f} ({np.sum(year == y)})" for y, v in yearly.items()))
    return marks, text


def main(option: str) -> None:
    if option not in ("", "--data", "--check"):
        raise SystemExit(f"unknown option {option}")
    listed = offers()
    if option == "--data":  # counts only
        years = np.array([str(o.record)[:4] for o in listed])
        for y in np.unique(years):
            of = [o for o, z in zip(listed, years) if z == y]
            print(y, "tender offers", len(of), "| guaranteed part known", sum(np.isfinite(o.sure) for o in of), "| published part known", sum(np.isfinite(o.published) for o in of), "| price known", sum(np.isfinite(o.price) for o in of),
                  "| settlement day known", sum(not np.isnat(o.settled) for o in of), "| symbol known", sum(bool(o.symbol) for o in of))
    s = load(STOP)
    found, lost = cases(s, listed)
    if option == "--data":
        print("stage 1:", len(found), "usable offers, left out:", lost)
        return
    index = market(s)
    if option == "--check":  # everything real except the moment: all offers move together by the same number of days, the offer price is made up
        luck, passed = np.random.default_rng(5), {}
        for above in (0.0, 0.05, 0.08, 0.10, 0.15):
            good, net = [], []
            for _ in range(150):
                shift, moved = int(luck.integers(60, len(s.days) - 60)), []
                for c in found:
                    length = c.sold - c.bought
                    a = (c.bought + shift) % (len(s.days) - length)
                    if np.isfinite(s.close[c.row, a]) and np.isfinite(s.close[c.row, a + length]):
                        moved.append(c._replace(bought=a, sold=a + length, offer=c.offer._replace(price=s.price[c.row, a] * (1 + above), record=s.days[min(a + BUY_BEFORE, len(s.days) - 1)])))
                good.append(all(judge(s, moved, index)[0].values()))
                net.append(np.mean([earned(s, c, index)[0] for c in moved]) / MONEY)
            passed[f"{above:.0%} above the price (earns {np.mean(net):+.1%})"] = f"{np.mean(good):.0%}"
        print("the real offers at another time with a made-up price. Passed:", passed)
        return
    marks, text = judge(s, found, index)
    print("STAGE 1:", text, "\n ", "PASS" if all(marks.values()) else "FAIL", {k: bool(v) for k, v in marks.items()})


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "")
