"""Do companies that rewrite their yearly report do worse afterwards, and those that leave it as it was better?
Plan and marks: docs/findings.md, "Rewritten yearly reports". Data: research/report_changes_data.py. Prices, look-alikes and blind lists: research/insiders.py. Costs and marks: research/short_sales.py.

Run from backend: python -W ignore -m research.report_changes --data | --check | (nothing: stage 1)
"""
import csv
import io
import re
import sys
import zipfile
from collections import Counter, defaultdict
from datetime import datetime

import numpy as np

from research.insiders import COST, FOLDER as BOSSES, HOLD, LAST_DAY, YEARS, blind, follow, groups, symbol, world
from research.report_changes_data import FOLDER
from research.sec_files import FOLDER as ACCOUNTS, quarters
from research.short_sales import gains, judge

VALID = 252  # trading days a comparison counts, until the next report
LONGER = 1.5  # a text that grew or shrank more than this is usually one whose main part sits in another file that year


def table(archive: zipfile.ZipFile, name: str):
    return csv.DictReader(io.TextIOWrapper(archive.open(name), encoding="utf-8", errors="replace"), delimiter="\t", quoting=csv.QUOTE_NONE)


def year_end(period: str, instance: str) -> np.datetime64:
    """The exact end of the business year. `period` is rounded to the end of a month, the name of the file often is not (jnj-20160103.xml)."""
    day = lambda text: np.datetime64(datetime.strptime(text, "%Y%m%d").date())
    end = day(period)
    for found in re.findall(r"(?<!\d)20\d{6}(?!\d)", instance):
        try:
            if abs(day(found) - end) <= np.timedelta64(16, "D"):
                return day(found)
        except ValueError:  # not a date
            pass
    return end


def filed() -> dict[tuple[int, int], np.datetime64]:
    """Company number and the calendar year in which its business year ended (that is how the texts are sorted): the day the report reached the SEC.
    With a corrected version, or two business years ending in one year, nobody knows which text we have. Then the last day counts, so it is never too early.
    A year that ended on 1 January and whose successor ends on 31 December is left out when we do not see the second report: the text may be that one."""
    out, ends = {}, defaultdict(set)
    for quarter in quarters("2013q1", "2017q4"):
        with zipfile.ZipFile(ACCOUNTS / f"{quarter}.zip") as z:
            for r in table(z, "sub.txt"):
                if r["form"] in ("10-K", "10-K/A", "10-KT", "10-KT/A") and len(r["filed"]) == len(r["period"]) == 8:
                    day = np.datetime64(f"{r['filed'][:4]}-{r['filed'][4:6]}-{r['filed'][6:]}")
                    end = year_end(r["period"], r["instance"])
                    key = int(r["cik"]), int(str(end)[:4])
                    out[key] = max(out.get(key, day), day)
                    ends[key].add(end)
    another = lambda key: len(ends[key]) == 1 and int(str(min(ends[key]) + 364)[:4]) == key[1]
    return {key: day for key, day in out.items() if not another(key)}


def numbers() -> dict[str, int]:
    """The share's short name: the company number the SEC used with it most often."""
    seen: dict[str, Counter] = {}
    for quarter in quarters(*YEARS[0]):
        with zipfile.ZipFile(BOSSES / f"{quarter}.zip") as z:
            for r in table(z, "SUBMISSION.tsv"):
                if r["ISSUERCIK"].isdigit():
                    seen.setdefault(symbol(r["ISSUERTRADINGSYMBOL"]), Counter())[int(r["ISSUERCIK"])] += 1
    return {s: c.most_common(1)[0][0] for s, c in seen.items() if s}


def signal(m: dict, which: str = "shared") -> np.ndarray:
    """Company x day: how alike the last two yearly reports are. Known from the trading day after the filing."""
    with np.load(FOLDER.with_name("report_changes.npz")) as z:
        longer = z["words"] / z["words_before"]
        like = {(int(c), int(y)): float(v) for c, y, v, n in zip(z["company"], z["year"], z[which], longer) if 1 / LONGER <= n <= LONGER}
    day_of, number, out = filed(), numbers(), np.full((len(m["names"]), len(m["days"])), np.nan)
    for k, n in enumerate(m["names"]):
        c = number.get(symbol(n))
        for year in range(2013, 2018):  # in this order: a newer report replaces the older one
            if (c, year) in like and (c, year) in day_of:
                known = max(day_of[c, year], day_of.get((c, year - 1), day_of[c, year]))  # both texts must be out
                t = int(np.searchsorted(m["days"], known, side="right"))
                out[k, t : t + VALID] = like[c, year]
    return out


def lists(m: dict, value: np.ndarray, end: int) -> tuple[list, list]:
    """For every renewal the fifth whose reports are most alike and the fifth that changed most, taken out of every look-alike group (size and last year's result)."""
    same, changed = [], []
    for t in range(m["first"], end, HOLD):
        group, high, low = groups(m, t), [], []
        for g in range(25):
            who = np.flatnonzero((group == g) & np.isfinite(value[:, t]))
            who = who[np.argsort(value[who, t], kind="stable")]
            n = len(who) // 5
            low += who[:n].tolist()
            high += who[len(who) - n :].tolist()
        same.append((t, np.array(sorted(high), dtype=np.int64)))
        changed.append((t, np.array(sorted(low), dtype=np.int64)))
    return same, changed


def main(option: str) -> None:
    if option not in ("", "--data", "--check"):
        raise SystemExit(f"unknown option {option}")
    m = world(0, bosses=False)
    value = signal(m)
    same, changed = lists(m, value, int(np.searchsorted(m["days"], LAST_DAY, side="right")) - HOLD)
    if option == "--data":  # counts only
        t = [t for t, _ in same]
        print(len(t), "periods", m["days"][t[0]], "to", m["days"][t[-1]], "| companies that can be bought", [int(m["usable"][:, x].sum()) for x in t[::8]], "| with two reports", [int((np.isfinite(value[:, x]) & m["usable"][:, x]).sum()) for x in t[::8]])
        print("in each list", [len(w) for _, w in same[::8]], "| likeness, tenths", [np.round(np.nanquantile(value[m["usable"][:, x], x], [0.1, 0.5, 0.9]), 3).tolist() for x in t[::8]],
              "| stays in the list of the next period", f"{np.mean([len(np.intersect1d(a, b)) / max(len(a), 1) for (_, a), (_, b) in zip(changed, changed[1:])]):.0%}")
        return
    luck = np.random.default_rng(6)
    chance = [gains(follow(m, blind(m, same, luck)), follow(m, blind(m, changed, luck))) for _ in range(150 if option else 1000)]
    names = dict(zip(chance[0], ("A, buying the fifth that changed least", "B, and betting against the fifth that changed most")))
    mine, theirs = follow(m, same), follow(m, changed)
    real, double = gains(mine, theirs), gains(mine, theirs, 2 * COST)
    for key, name in names.items():
        all_ = np.array([c[key].mean() for c in chance])
        if option == "--check":  # blind lists with a planted lead and the real lists' larger swings, never the real result
            second = (real[key] - double[key]).mean()  # what costs take a second time
            more = max(real[key].std(ddof=1) ** 2 - np.mean([c[key].std(ddof=1) ** 2 for c in chance]), 0) ** 0.5
            for skill in (0, 0.002, 0.004, 0.006, 0.01):
                ok = [all(judge(d := c[key] - all_.mean() + skill + luck.normal(0, more, len(same)), all_ - all_.mean(), d - second)[0].values()) for c in chance]
                print(f"{name}: planted {skill * 12:.0%} a year after costs, passed {np.mean(ok):.0%} (spread of a period {real[key].std(ddof=1):.1%})")
            continue
        marks, text = judge(real[key], all_, double[key])
        print(f"{name}: {text}\n  {'PASS' if all(marks.values()) else 'FAIL'} { {k: bool(v) for k, v in marks.items()} }")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "")
