"""The lottery of new listings: what does one small investor earn who applies for one lot of everything?

Run from backend: python -m research.listings --data | --check | (nothing: stage 1) | --exam        plan and marks: docs/findings.md, "the lottery of new listings"
Data: Kaggle rohandeogaonkar/india-mainboard-ipos-20yr, CC BY 4.0, in data/ipo.
"""
import csv
import io
import re
import sys
import zipfile
from pathlib import Path

import numpy as np

FILE = Path(__file__).parents[2] / "data" / "ipo" / "rohandeogaonkar.zip"
STAGES = [("2013-01-01", "2019-12-31"), ("2020-01-01", "2026-12-31")]
SALE, FIXED, TAX = 0.0015, 40.0, 0.20  # costs of a sale (part and rupees), tax on a year's profit


def number(text: str | None) -> float:
    try:
        return float((text or "").replace(",", ""))
    except ValueError:
        return np.nan


def day(text: str) -> np.datetime64:
    """'24-Dec-2026' as a day."""
    ok = re.fullmatch(r"(\d{1,2})-([A-Z][a-z]{2})-(\d{4})", (text or "").strip())
    months = "JanFebMarAprMayJunJulAugSepOctNovDec"
    return np.datetime64(f"{ok[3]}-{months.index(ok[2]) // 3 + 1:02}-{int(ok[1]):02}") if ok else np.datetime64("NaT", "D")


def short(name: str) -> str:
    return re.sub(r"[^a-z0-9]", "", re.sub(r"\b(ltd|limited|ipo)\b\.?", "", name.lower()))


def load() -> dict[str, np.ndarray]:
    """One row per listing: company, last day to apply, first day of trading, issue price, first and last price of the first day, times asked for, lot."""
    with zipfile.ZipFile(FILE) as z:
        table = lambda n: list(csv.DictReader(io.StringIO(z.read(n).decode("utf-8-sig", "replace"))))
        listing, asked, lots = table("cg_listing.csv"), {r["cg_ipo_id"]: r for r in table("cg_subs.csv")}, {}
        issues = {r["cg_ipo_id"]: r for r in table("cg_issue.csv")}
        for r in table("finalipodata.csv"):
            lots[short(r["Name"])] = number(r["Lot size"])
    rows = []
    for r in listing:
        a = asked.get(r["cg_ipo_id"], {})
        rows.append((r["company"], day(a.get("Closing Date") or issues.get(r["cg_ipo_id"], {}).get("Closing Date", "")), day(r["Listing Date"]), number(r["Issue Price (Rs.)"]),
                     number(r["Open Price on Listing (Rs.)"]), number(r["Close Price on Listing (Rs.)"]), number(a.get("Retail (x)")), lots.get(short(r["company"]), np.nan)))
    d = {k: np.array(v) for k, v in zip(("name", "apply", "list", "issue", "open", "close", "asked", "lot"), zip(*dict.fromkeys(rows)))}
    with zipfile.ZipFile(FILE.with_name("manitmehta.zip")) as z:  # four first prices that are missing or 0
        other = {short(r["IPO_Name"]): number(r["List Price (Rs.)"]) for r in csv.DictReader(io.StringIO(z.read("IPOs_2010_2025.csv").decode("utf-8-sig", "replace")))}
    for name, there in (("Wonderla Holidays Ltd.", "wonderlaholidays"), ("Xelpmoc Design & Tech Ltd.", "xelpmocdesignandtechnologies"), ("DCX Systems Ltd.", "dcxsystems"), ("Udayshivakumar Infra Ltd.", "udayshivakumarinfosolutions")):
        d["open"][d["name"] == name] = other[there]
    d["list"][d["name"] == "Wonderla Holidays Ltd."] = np.datetime64("2014-05-09")  # day and month were swapped
    wait = (d["list"] - d["apply"]).astype(int)
    d = {k: v[(wait >= 0) & (wait <= 60) | np.isnat(d["apply"])] for k, v in d.items()}  # two companies of 2007 stand in 2019
    order = np.argsort(d["list"], kind="stable")
    return {k: v[order] for k, v in d.items()}


def expected(d: dict, price: str = "open", halved: bool = False) -> np.ndarray:
    """Rupees one application earns on average, before tax."""
    chance = np.where(d["asked"] > 0, np.minimum(1, 1 / np.maximum(d["asked"], 1e-9)), np.nan)
    paid = d["issue"] * d["lot"]
    won = (d[price] - d["issue"]) * d["lot"] - SALE * d[price] * d["lot"] - FIXED
    if halved:  # half the chance of a gain, twice the chance of a loss
        chance = np.where(d["asked"] > 1, np.where(won > 0, chance / 2, np.minimum(1, 2 * chance)), chance)
    return np.where(np.isfinite(chance), chance * won, np.where(d[price] > d["issue"], 0.0, won)) * (paid > 0)


def most_blocked(d: dict) -> float:
    """The most money that is blocked on one day, from the last day to apply until the first day of trading."""
    start = np.where(np.isnat(d["apply"]), d["list"] - np.timedelta64(12, "D"), d["apply"])
    paid = d["issue"] * d["lot"]
    return max(float(paid[(start <= t) & (d["list"] >= t)].sum()) for t in np.unique(start))


def judge(d: dict, exam: bool) -> tuple[dict, str]:
    e = expected(d)
    month, year = d["list"].astype("datetime64[M]"), d["list"].astype("datetime64[Y]")
    monthly = np.array([e[month == m].sum() for m in np.unique(month)])
    yearly = np.array([e[year == y].sum() for y in np.unique(year)])
    t = monthly.mean() / monthly.std(ddof=1) * len(monthly) ** 0.5
    years = (d["list"].max() - d["list"].min()).astype(int) / 365.25
    after_tax = np.where(yearly > 0, yearly * (1 - TAX), yearly).sum() / years
    money = most_blocked(d)
    marks = {"t": t > (2 if exam else 3), "years": np.mean(yearly > 0) >= 0.75, "sold at the end of the day": expected(d, "close").sum() > 0, "half the chance": expected(d, halved=True).sum() > 0,
             "without the best five": np.sort(e)[:-5].sum() > 0}
    text = (f"{len(e)} listings in {years:.1f} years, {e.mean():+.0f} rupees each (t {t:+.2f}), after tax {after_tax:+,.0f} a year on at most {money:,.0f} blocked ({after_tax / money:+.0%}), "
            f"{np.mean(yearly > 0):.0%} of the years positive, end of the day {expected(d, 'close').mean():+.0f}, half the chance {expected(d, halved=True).mean():+.0f}, "
            f"without the best five {np.sort(e)[:-5].mean():+.0f}; the average first price is {np.mean(d['open'] / d['issue'] - 1):+.1%}, what the winners get {np.average(d['open'] / d['issue'] - 1, weights=np.minimum(1, 1 / np.maximum(np.nan_to_num(d['asked'], nan=1), 1e-9))):+.1%}")
    return marks, text


def part(d: dict, stage: int) -> dict:
    a, b = (np.datetime64(x) for x in STAGES[stage])
    keep = (d["list"] >= a) & (d["list"] <= b) & np.isfinite(d["issue"]) & (d["open"] > 0) & (d["close"] > 0) & np.isfinite(d["lot"])
    return {k: v[keep] for k, v in d.items()}


def main(option: str) -> None:
    if option not in ("", "--data", "--check", "--exam"):
        raise SystemExit(f"unknown option {option}")
    d = load()
    if option == "--data":  # counts only
        for k, (a, b) in enumerate(STAGES):
            inside = (d["list"] >= np.datetime64(a)) & (d["list"] <= np.datetime64(b))
            print(f"{a[:4]} to {b[:4]}: {inside.sum()} listings, usable {len(part(d, k)['list'])}, missing " + ", ".join(f"{n} {int((~np.isfinite(d[n][inside])).sum())}" for n in ("issue", "open", "close", "asked", "lot"))
                  + f", one lot costs {np.nanpercentile((d['issue'] * d['lot'])[inside], [0, 5, 50, 95, 100]).round()}")
    elif option == "--check":  # gains of our own making with the real numbers of requests: the more people ask, the better the listing
        luck, real = np.random.default_rng(1), part(d, 0)
        for gain, link in ((0.0, 0.05), (0.10, 0.05), (0.15, 0.05), (0.20, 0.05), (0.0, 0.09), (0.15, 0.09), (0.20, 0.09)):
            passed = []
            for _ in range(300):
                wish = np.log(np.nan_to_num(real["asked"], nan=1.0) + 0.5)
                g = gain + link * (wish - wish.mean()) / wish.std() + luck.normal(0, 0.28, len(wish))  # as much chance as research on Indian listings found
                w = real | {"open": real["issue"] * (1 + np.maximum(g, -0.5)), "close": real["issue"] * (1 + np.maximum(g + luck.normal(0, 0.06, len(g)), -0.5))}
                passed.append(all(judge(w, False)[0].values()))
            print(f"made-up listings that gain {gain:+.0%} on average, link with requests {link}: passed {np.mean(passed):.0%}")
    else:
        for stage in (0, 1) if option == "--exam" else (0,):
            marks, text = judge(part(d, stage), bool(stage))
            print(f"{'EXAM' if stage else 'STAGE 1'}: {text}\n  {'PASS' if all(marks.values()) else 'FAIL'} { {k: bool(v) for k, v in marks.items()} }")
            if not all(marks.values()):
                break


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "")
