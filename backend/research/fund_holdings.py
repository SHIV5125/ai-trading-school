"""Do shares that more big funds own than a quarter ago do better afterwards, and those that funds left do worse?
Plan and marks: docs/findings.md, "What the big funds buy". Data: research/fund_holdings_data.py. Prices, look-alikes, blind lists: research/insiders.py. Lists: research/report_changes.py. Costs and marks: research/short_sales.py.

Run from backend: python -W ignore -m research.fund_holdings --pack | --data | --check | (nothing: stage 1)
"""
import csv
import io
import json
import sys
import zipfile
from collections import defaultdict
from datetime import datetime

import numpy as np

from research.fund_holdings_data import FOLDER
from research.insiders import COST, HOLD, LAST_DAY, blind, follow, world
from research.report_changes import lists
from research.short_sales import gains, judge, plain

QUARTERS = [np.datetime64(f"{y}-{d}") for y in range(2013, 2018) for d in ("03-31", "06-30", "09-30", "12-31")][1:19]  # June 2013 to September 2017
PRESIDENTS_DAY = ["2015-02-16", "2016-02-15"]  # the only holidays on which the 45th day, or the Monday after it, fell
OWNERS = 5  # a share needs this many owners in both quarters: a new share or a new share number is no purchase
NEAR = np.timedelta64(200, "D")  # a short name belongs to the share number that carried it around that time
SETTLED = np.timedelta64(30, "D")  # a share number must have existed this long before the earlier quarter ended
SAME_PRICE = 0.05  # a share number whose price is usually further from ours belongs to another company with the same short name


def deadline(quarter: np.datetime64) -> np.datetime64:
    """The last day on which funds may report a quarter: 45 days after its end, or the next working day."""
    return np.busday_offset(quarter + 45, 0, roll="forward", holidays=PRESIDENTS_DAY)


def rows(archive: zipfile.ZipFile, name: str):
    inside = next(n for n in archive.namelist() if n.upper().endswith(name))
    return csv.DictReader(io.TextIOWrapper(archive.open(inside), encoding="utf-8", errors="replace"), delimiter="\t", quoting=csv.QUOTE_NONE)


def date(text: str) -> np.datetime64:
    return np.datetime64(datetime.strptime(text, "%d-%b-%Y").date())


def share_number(text: str) -> str:
    """The 8 signs of a share number without its check digit. Short ones lost zeros at the front, or the check digit at the end: the check digit tells which."""
    text = text.strip().upper()
    whole = text.zfill(9)
    if len(text) >= 9:
        return whole[:8]
    total = 0
    for i, sign in enumerate(whole[:8]):
        value = (int(sign, 36) if sign.isascii() and sign.isalnum() else "*@#".find(sign) + 36) * (1 + i % 2)
        total += value // 10 + value % 10
    return whole[:8] if whole[8] == str(-total % 10) else text.zfill(8)


def read(file) -> dict[np.datetime64, set[tuple[int, str]]]:
    """Fund and share number (8 signs, without the check digit) for every quarter reported in time. No options, no bonds."""
    found = defaultdict(set)
    with zipfile.ZipFile(file) as z:
        report = {}
        for r in rows(z, "SUBMISSION.TSV"):
            quarter = date(r["PERIODOFREPORT"])
            if r["SUBMISSIONTYPE"] in ("13F-HR", "13F-HR/A") and quarter in QUARTERS and quarter < date(r["FILING_DATE"]) <= deadline(quarter):
                report[r["ACCESSION_NUMBER"]] = (quarter, int(r["CIK"]))
        for r in rows(z, "INFOTABLE.TSV"):
            if r["ACCESSION_NUMBER"] in report and r["SSHPRNAMTTYPE"] == "SH" and not r["PUTCALL"]:
                quarter, fund = report[r["ACCESSION_NUMBER"]]
                found[quarter].add((fund, share_number(r["CUSIP"])))
    return found


def names() -> dict[str, dict[str, list]]:
    """Short name -> share number -> first and last day on which the SEC's list used both together, and one price a month. Kept from the first time, it takes a minute."""
    kept, seen = FOLDER / "names.json", defaultdict(dict)
    if kept.exists():
        return {name: {n: [np.datetime64(first), np.datetime64(last), prices] for n, (first, last, prices) in own.items()} for name, own in json.loads(kept.read_text(encoding="utf-8")).items()}
    for file in sorted((FOLDER / "names").glob("*.zip")):
        with zipfile.ZipFile(file) as z:
            for line in z.read(z.namelist()[0]).decode("latin-1").splitlines()[1:]:
                part = line.split("|")
                if len(part) < 4 or not part[0].isdigit() or not (name := plain(part[2].strip())):
                    continue
                day, number = np.datetime64(f"{part[0][:4]}-{part[0][4:6]}-{part[0][6:]}"), share_number(part[1])
                old = seen[name].setdefault(number, [day, day, []])
                old[:2] = min(old[0], day), max(old[1], day)
                price = part[5].strip() if len(part) > 5 else ""
                if price.replace(".", "", 1).isdigit() and float(price) > 0 and day <= LAST_DAY and (not old[2] or old[2][-1][0][:7] != str(day)[:7]):
                    old[2].append([str(day), float(price)])
    kept.write_text(json.dumps({name: {n: [str(first), str(last), prices] for n, (first, last, prices) in own.items()} for name, own in seen.items()}), encoding="utf-8")
    return seen


def pack() -> None:
    """One small file per quarter: which fund (first column) owned which share number (second column)."""
    whole = defaultdict(set)
    for file in sorted((FOLDER / "holdings").glob("*.zip")):
        for quarter, pairs in read(file).items():
            whole[quarter] |= pairs
        print(file.name, {str(q): len(p) for q, p in whole.items()}, flush=True)
        for quarter in [q for q in whole if f"{file.name[:4]}-{int(file.name[5]) * 3:02d}" >= str(deadline(q))[:7]]:  # no report in time can follow
            pairs = sorted(whole.pop(quarter))
            np.savez_compressed(FOLDER / f"{quarter}.npz", fund=np.array([p[0] for p in pairs], np.int32), number=np.array([p[1] for p in pairs], "S8"))


def another(prices: list, days: np.ndarray, close: np.ndarray) -> bool:
    """Does this share number belong to another company? The SEC's list shows the price of the day before."""
    gaps = []
    for day, price in prices:
        t = int(np.searchsorted(days, np.datetime64(day))) - 1
        around = close[max(t - 1, 0) : t + 2] if t >= 0 else close[:0]
        if np.isfinite(around).any():
            gaps.append(np.nanmin(np.abs(np.log(price / around))))
    return bool(gaps) and float(np.median(gaps)) > SAME_PRICE


def change(before: dict[str, np.ndarray], after: dict[str, np.ndarray], numbers: list[list[str]], young: set[str] = frozenset()) -> np.ndarray:
    """For every company: the part of the funds that own it after, minus the part before. Only funds that reported both quarters.
    No signal when its main share number changed or is young: then funds only write a new number, they buy nothing."""
    both = np.intersect1d(before["fund"], after["fund"])
    out, counts, main = np.full(len(numbers), np.nan), [], []
    for q in (before, after):
        keep = np.isin(q["fund"], both)
        order = np.argsort(q["number"][keep], kind="stable")
        number, fund = q["number"][keep][order], q["fund"][keep][order]
        start = lambda n, side: int(np.searchsorted(number, n.encode(), side=side))
        main.append([max(own, key=lambda n: start(n, "right") - start(n, "left")) if own else "" for own in numbers])
        counts.append([len(np.unique(np.concatenate([fund[start(n, "left") : start(n, "right")] for n in own]))) if own else 0 for own in numbers])
    old, new = np.array(counts, dtype=float)
    known = (np.minimum(old, new) >= OWNERS) & np.array([a == b and b not in young for a, b in zip(*main)])
    out[known] = (new - old)[known] / len(both)
    return out


def signal(m: dict) -> np.ndarray:
    """Company x day. A quarter counts from the trading day after the last day for reports, until the next one."""
    out, seen, before, began = np.full((len(m["names"]), len(m["days"])), np.nan), names(), None, {}
    for own in seen.values():
        for n, (first, *_) in own.items():
            began[n] = min(began.get(n, first), first)
    mine = [{n: x for n, x in seen.get(plain(name), {}).items() if not another(x[2], m["days"], close)} for name, close in zip(m["names"], m["close"])]
    for last_quarter, quarter in zip([None, *QUARTERS], QUARTERS):
        with np.load(FOLDER / f"{quarter}.npz") as z:
            after = {k: z[k] for k in ("fund", "number")}
        if before is not None:
            own = [[n for n, (first, last, _) in x.items() if first - NEAR <= quarter <= last + NEAR] for x in mine]
            young = {n for n, first in began.items() if first > last_quarter - SETTLED}
            out[:, int(np.searchsorted(m["days"], deadline(quarter), side="right")) :] = change(before, after, own, young)[:, None]
        before = after
    return out


def main(option: str) -> None:
    if option not in ("", "--pack", "--data", "--check"):
        raise SystemExit(f"unknown option {option}")
    if option == "--pack":
        return pack()
    m = world(0, bosses=False)
    value = signal(m)
    entering, leaving = lists(m, value, int(np.searchsorted(m["days"], LAST_DAY, side="right")) - HOLD)
    if option == "--data":  # counts only
        t = [t for t, _ in entering]
        print(len(t), "periods", m["days"][t[0]], "to", m["days"][t[-1]], "| companies that can be bought", [int(m["usable"][:, x].sum()) for x in t[::8]], "| with a signal", [int((np.isfinite(value[:, x]) & m["usable"][:, x]).sum()) for x in t[::8]])
        print("in each list", [len(w) for _, w in entering[::8]], "| change in the part of funds, tenths", [np.round(np.nanquantile(value[m["usable"][:, x], x], [0.1, 0.5, 0.9]), 4).tolist() for x in t[::8]],
              "| stays in the list of the next period", f"{np.mean([len(np.intersect1d(a, b)) / max(len(a), 1) for (_, a), (_, b) in zip(leaving, leaving[1:])]):.0%}")
        return
    luck = np.random.default_rng(8)
    chance = [gains(follow(m, blind(m, entering, luck)), follow(m, blind(m, leaving, luck))) for _ in range(150 if option else 1000)]
    title = dict(zip(chance[0], ("A, buying the fifth that funds entered", "B, and betting against the fifth that funds left")))
    mine, theirs = follow(m, entering), follow(m, leaving)
    real, double = gains(mine, theirs), gains(mine, theirs, 2 * COST)
    for key, name in title.items():
        all_ = np.array([c[key].mean() for c in chance])
        if option == "--check":  # blind lists with a planted lead and the real lists' larger swings, never the real result
            more = max(real[key].std(ddof=1) ** 2 - np.mean([c[key].std(ddof=1) ** 2 for c in chance]), 0) ** 0.5
            second = (real[key] - double[key]).mean()  # what costs take a second time
            for skill in (0, 0.002, 0.004, 0.006, 0.01):
                ok = [all(judge(d := c[key] - all_.mean() + skill + luck.normal(0, more, len(entering)), all_ - all_.mean(), d - second)[0].values()) for c in chance]
                print(f"{name}: planted {skill * 12:.0%} a year after costs, passed {np.mean(ok):.0%} (spread of a period {real[key].std(ddof=1):.1%})")
            continue
        marks, text = judge(real[key], all_, double[key])
        print(f"{name}: {text}\n  {'PASS' if all(marks.values()) else 'FAIL'} { {k: bool(v) for k, v in marks.items()} }")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "")
