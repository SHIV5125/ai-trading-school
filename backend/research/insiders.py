"""Company bosses who buy their own shares: do those companies do better afterwards?

Run from backend: python -W ignore -m research.insiders --download | --spread | --check | (nothing: stage 1) | --exam
Plan and marks: docs/findings.md, "company bosses buying their own shares". Reports: SEC, Insider Transactions Data Sets. Prices: data/shares_us.
"""
import csv
import io
import json
import re
import sys
import time
import zipfile
from pathlib import Path

import httpx
import numpy as np

from research.account_signals import PRICES, prices
from research.sec_files import ask, quarters

FOLDER = Path(__file__).parents[2] / "data" / "insiders"
URL = "https://www.sec.gov/files/structureddata/data/insider-transactions-data-sets/{0}_form345.zip"
YEARS = [("2014q1", "2018q1"), ("2024q3", "2026q1")]  # the two periods with dead companies in the prices
LAST_DAY = np.datetime64("2017-11-09")  # after this day the prices of the first period no longer say when shares were split
HOLD, LIST = 21, 63  # trading days between two renewals, and how long a purchase counts
LEAST = 10_000  # dollars a person must spend
COST = 0.002  # for every buy and every sale
NO_SHARES = re.compile(r"\bPREF|\bNOTES?\b|DEBENTURE|WARRANT|\bBONDS?\b|\bUNITS?\b|\bOPTIONS?\b", re.I)
FUND = re.compile(r"\bFUNDS?\b|\bMUNI|\bETF\b|^(BLACKROCK|EATON VANCE|GABELLI|GAMCO|MFS|INVESCO|CALAMOS|ANGEL OAK)\b.*\bTRUST\b", re.I)


def download() -> None:
    FOLDER.mkdir(exist_ok=True)
    with httpx.Client(timeout=120, headers={"User-Agent": "python-research-client/1.0"}) as client:
        for first, last in YEARS:
            for q in quarters(first, last):
                file = FOLDER / f"{q}.zip"
                if file.exists():
                    continue
                answer = ask(client, URL.format(q))
                if answer.status_code != 200 or answer.content[:2] != b"PK":
                    raise SystemExit(f"{q}: the SEC answered {answer.status_code}")
                file.write_bytes(answer.content)
                time.sleep(3)


def symbol(text: str) -> str:
    """One way to write a symbol: 'NYSE: brk.b' and 'BRK_B' become 'BRK-B'."""
    return re.sub(r"[._/ ]+", "-", text.upper().split(":")[-1].strip(" ()[]\"'"))


def date(text: str) -> np.datetime64:
    """'30-MAY-2014' as a day, not-a-time when it is missing."""
    months = "JANFEBMARAPRMAYJUNJULAUGSEPOCTNOVDEC"
    ok = re.fullmatch(r"(\d\d)-([A-Z]{3})-(\d{4})", text.strip().upper())
    return np.datetime64(f"{ok[3]}-{months.index(ok[2]) // 3 + 1:02}-{ok[1]}") if ok else np.datetime64("NaT", "D")


def rows(archive: zipfile.ZipFile, name: str):
    return csv.DictReader(io.TextIOWrapper(archive.open(name), encoding="utf-8", errors="replace"), delimiter="\t", quoting=csv.QUOTE_NONE)


def read(path) -> tuple[list[tuple], set[str]]:
    """Purchases of one quarter: (symbol, filed, bought, person, dollars, price), one per report and day; and the symbols of all companies that report."""
    with zipfile.ZipFile(path) as z:
        reports, companies = {}, set()
        for r in rows(z, "SUBMISSION.tsv"):
            if FUND.search(r["ISSUERNAME"] or ""):
                continue
            name = symbol(r["ISSUERTRADINGSYMBOL"] or "")
            companies.add(name)
            if r["DOCUMENT_TYPE"] == "4":
                reports[r["ACCESSION_NUMBER"]] = (name, date(r["FILING_DATE"]))
        boss: dict[str, int] = {}
        for r in rows(z, "REPORTINGOWNER.tsv"):
            if re.search("DIRECTOR|OFFICER", r["RPTOWNER_RELATIONSHIP"] or "", re.I):
                a, person = r["ACCESSION_NUMBER"], int(r["RPTOWNERCIK"])
                boss[a] = min(person, boss.get(a, person))  # one report is one person, also when a family signs it together
        spent: dict[tuple, list[float]] = {}
        for r in rows(z, "NONDERIV_TRANS.tsv"):
            a = r["ACCESSION_NUMBER"]
            if r["TRANS_CODE"] != "P" or r["TRANS_ACQUIRED_DISP_CD"] != "A" or a not in reports or a not in boss or NO_SHARES.search(r["SECURITY_TITLE"] or ""):
                continue
            shares, price = float(r["TRANS_SHARES"] or 0), float(r["TRANS_PRICEPERSHARE"] or 0)
            if shares > 0 and price > 0:
                s = spent.setdefault((a, date(r["TRANS_DATE"])), [0.0, 0.0])
                s[0] += shares
                s[1] += shares * price
    return [(*reports[a], day, boss[a], money, money / shares, a) for (a, day), (shares, money) in spent.items()], companies


def world(which: int, bosses: bool = True) -> dict:
    """Prices of one period and the purchases that count: company, day of the list (first trading day after the report), person.
    Without the bosses' purchases it takes seconds instead of more than a minute: the list of companies is kept from the first time."""
    kept, parts = FOLDER / f"companies{which}.json", []
    if bosses or not kept.exists():
        parts = [read(FOLDER / f"{q}.zip") for q in quarters(*YEARS[which])]
        kept.write_text(json.dumps(sorted(set().union(*(c for _, c in parts)))), encoding="utf-8")
    companies = set(json.loads(kept.read_text(encoding="utf-8"))) - {"", "NONE", "N-A", "NA"}
    with np.load(PRICES[which]) as z:
        named = {n: symbol(n) for n in z["Symbol__names"].tolist()}
    m = prices(PRICES[which], {n for n, s in named.items() if s in companies})
    if not bosses:
        return m
    row = {named[n]: k for k, n in enumerate(m["names"])}
    close, days, found, dropped = m["close"], m["days"], {}, 0
    for name, filed, day, person, money, price, report in (p for part, _ in parts for p in part):
        if name not in row or np.isnat(day) or np.isnat(filed) or day > filed:
            continue
        t = int(np.searchsorted(days, day, side="right")) - 1
        real = close[row[name], t] if t >= 0 else np.nan
        if not 0.5 <= price / real <= 2:
            dropped += 1
            continue
        f = found.setdefault(report, [row[name], int(np.searchsorted(days, filed, side="right")), person, 0.0])
        f[3] += money
    m["purchases"] = np.array([f[:3] for f in found.values() if f[3] >= LEAST], dtype=np.int64)
    m["dropped"] = dropped
    return m


def lists(m: dict, people: int, end: int) -> list[tuple[int, np.ndarray]]:
    """For every renewal the companies to hold: at least `people` different bosses bought and reported in the last 63 trading days."""
    who, day, person = m["purchases"].T
    out = []
    for t in range(m["first"], end, HOLD):
        now = (day <= t) & (day > t - LIST)
        pairs = np.unique(np.stack([who[now], person[now]], axis=1), axis=0)
        count = np.bincount(pairs[:, 0], minlength=len(m["names"]))
        out.append((t, np.flatnonzero((count >= people) & m["usable"][:, t])))
    return out


def groups(m: dict, t: int) -> np.ndarray:
    """The look-alike group (0 to 24) of every company on day t, -1 if it cannot be bought: fifth by traded money and fifth by the last year's result."""
    can = np.flatnonzero(m["usable"][:, t])
    fifth = lambda v: np.argsort(np.argsort(v, kind="stable")) * 5 // len(v)
    out = np.full(len(m["names"]), -1)
    out[can] = fifth(m["money"][can, t]) * 5 + fifth(m["sum"][can, t] - m["sum"][can, max(t - 252, 0)])
    return out


def month(m: dict, t: int) -> tuple[np.ndarray, np.ndarray, np.ndarray, float]:
    """What everything did in the 21 days after day t: every company, its look-alike group, the average of the groups and of all. Kept, because every blind list needs it."""
    saved = m.setdefault("months", {})
    if t not in saved:
        result, group = np.exp(m["sum"][:, t + HOLD] - m["sum"][:, t]) - 1, groups_of(m, t)[0]
        can = group >= 0
        saved[t] = (result, group, np.bincount(group[can], result[can], 25) / np.maximum(np.bincount(group[can], minlength=25), 1), float(result[can].mean()))
    return saved[t]


def follow(m: dict, held: list[tuple[int, np.ndarray]]) -> dict[str, np.ndarray]:
    """Monthly results before costs, what is traded, the average of all companies and of the look-alikes."""
    out = {k: np.zeros(len(held)) for k in ("mine", "traded", "all", "alike")}
    money = np.zeros(len(m["names"]))  # share of the money in every company, after a month of moving prices
    for k, (t, who) in enumerate(held):
        result, group, average, out["all"][k] = month(m, t)
        want = np.zeros(len(money))
        if len(who):
            want[who] = 1 / len(who)
            out["mine"][k], out["alike"][k] = result[who].mean(), average[group[who]].mean()
        out["traded"][k] = np.abs(want - money).sum()
        money = want * (1 + result) / (1 + out["mine"][k])
    return out


def blind(m: dict, held: list[tuple[int, np.ndarray]], luck) -> list[tuple[int, np.ndarray]]:
    """Every company is replaced by a random look-alike when it joins the list, and the double stays as long as the company does."""
    double: dict[int, int] = {}
    out = []
    for t, who in held:
        group, members = groups_of(m, t)
        now = set(who.tolist())
        double = {w: d for w, d in double.items() if w in now and m["usable"][d, t]}
        used = set(double.values())
        for w in now - set(double):
            like = members[group[w]]
            pick = int(like[luck.integers(len(like))])
            while pick in used and len(used.intersection(like.tolist())) < len(like):
                pick = int(like[luck.integers(len(like))])
            double[w] = pick
            used.add(pick)
        out.append((t, np.unique(np.fromiter(double.values(), dtype=np.int64, count=len(double)))))
    return out


def groups_of(m: dict, t: int) -> tuple[np.ndarray, list[np.ndarray]]:
    saved = m.setdefault("groups", {})
    if t not in saved:
        g = groups(m, t)
        saved[t] = (g, [np.flatnonzero(g == k) for k in range(25)])
    return saved[t]


def t_value(d: np.ndarray) -> float:
    return float(d.mean() / d.std(ddof=1) * len(d) ** 0.5)


def judge(r: dict, luck: np.ndarray, exam: bool, cost: float = COST) -> tuple[dict, str]:
    """`luck`: yearly growth before costs of the blind lists."""
    mine, periods = r["mine"] - cost * r["traded"], 252 / HOLD
    grow = lambda x: np.expm1(np.log1p(x).mean() * periods)
    ahead, alike, half = mine - r["all"], mine - r["alike"], len(mine) // 2
    lead = grow(mine) - grow(r["all"])
    better = float(np.mean(luck >= grow(r["mine"]))) if len(luck) else np.nan
    text = (f"{len(mine)} periods: {grow(mine):+.1%} a year after costs, all companies {grow(r['all']):+.1%}, ahead {lead:+.1%} (t {t_value(ahead):+.2f}), "
            f"of look-alikes t {t_value(alike):+.2f}, halves {ahead[:half].mean():+.2%} {ahead[half:].mean():+.2%} a period, traded {r['traded'][1:].mean():.0%}, {better:.1%} of blind lists as good")
    if exam:
        double = r["mine"] - 2 * cost * r["traded"] - r["all"]
        return {"t": t_value(ahead) > 1.65, "look-alikes": t_value(alike) > 1.65, "double costs": double.mean() > 0}, text + f", double costs {double.mean():+.2%} a period"
    return {"t": t_value(ahead) > 3, "3% a year": lead >= 0.03, "look-alikes": t_value(alike) > 2, "halves": min(ahead[:half].mean(), ahead[half:].mean()) > 0, "not luck": better <= 0.01}, text


def growth(r: dict) -> float:
    return float(np.expm1(np.log1p(r["mine"]).mean() * 252 / HOLD))


def main(option: str) -> None:
    if option == "--download":
        return download()
    if option not in ("", "--exam", "--spread", "--check"):
        raise SystemExit(f"unknown option {option}")
    m = world(0)
    end = int(np.searchsorted(m["days"], LAST_DAY, side="right")) - HOLD
    passed = []
    for name, people in (("A, one boss bought", 1),):  # B, two bosses, was dropped before the run: too few companies to notice a lead of 0.8% a month
        held = lists(m, people, end)
        real = follow(m, held)
        sizes = [len(w) for _, w in held]
        if option == "--spread":  # never the direction
            for what in ("all", "alike"):
                d = real["mine"] - real[what]
                print(f"{name}: {len(held)} periods, {min(sizes)} to {max(sizes)} companies, spread of the lead over {what} {d.std(ddof=1):.2%}, needed for t 3: {3 * d.std(ddof=1) / len(d) ** 0.5:.2%} a period")
            continue
        luck = np.random.default_rng(1)
        doubles = [follow(m, blind(m, held, luck)) for _ in range(1000 if option != "--check" else 300)]
        chance = np.array([growth(r) for r in doubles])
        if option == "--check":  # the blind lists play the bosses, with a planted lead
            swing = lambda r: float((r["mine"] - r["all"]).std(ddof=1))
            more = max(swing(real) ** 2 - np.mean([swing(r) ** 2 for r in doubles]), 0) ** 0.5  # the real list swings more than its doubles
            for skill in (0, 0.004, 0.006, 0.008):
                ok = [all(judge(r | {"mine": r["mine"] + skill + luck.normal(0, more, len(held))}, chance, False)[0].values()) for r in doubles]
                print(f"{name}: planted lead {skill:.1%} a period, passed {np.mean(ok):.0%}", flush=True)
            continue
        marks, text = judge(real, chance, False)
        print(f"{name}, {min(sizes)} to {max(sizes)} companies: {text}\n  {'PASS' if all(marks.values()) else 'FAIL'} { {k: bool(v) for k, v in marks.items()} }")
        if all(marks.values()):
            passed.append((name, people))
    if option == "--exam" and passed:
        m = world(1)
        end = min(len(m["days"]) - HOLD, int(m["purchases"][:, 1].max()) + 1)  # until the last report we have
        for name, people in passed:
            marks, text = judge(follow(m, lists(m, people, end)), np.array([]), True)
            print(f"EXAM {name}: {text}\n  {'PASS' if all(marks.values()) else 'FAIL'} { {k: bool(v) for k, v in marks.items()} }")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "")
