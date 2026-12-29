"""Prepares the 212 published signals for research.published_factory. Runs on GitHub (branch research/published_prepare), because it needs 2 GB and pyarrow.

Data: Chen and Zimmermann, Open Source Asset Pricing, release 2026.10, CC BY 4.0, https://huggingface.co/datasets/OpenSourceAP/CrossSection
Prints counts only, never a result of a signal. The small file fifths.npz arrives with the answer.
"""
import csv
import subprocess
import sys
from pathlib import Path

import httpx
import numpy as np

SITE = "https://huggingface.co/datasets/OpenSourceAP/CrossSection/resolve/Data-Release-2026.10/"
FILES = ("SignalDoc.csv", "Portfolios/Full Sets Alt/PredictorAltPorts_QuintilesVW.parquet", "Firm Level Characteristics/signed_predictors_dl_wide.parquet")
FEWEST = 20  # companies in a fifth, otherwise its result does not count
LEFT_OUT = {"DelBreadth", "IO_ShortInterest", "Activism1", "Activism2",  # use the holdings of big investors up to 45 days before they were public
            "Price", "Size", "STreversal"}  # not in the company file, so their trading cannot be measured


def download(folder: Path) -> list[Path]:
    out = []
    for name in FILES:
        file = folder / name.split("/")[-1]
        if not file.exists():
            with httpx.stream("GET", SITE + name.replace(" ", "%20"), timeout=120, follow_redirects=True) as r, open(file, "wb") as f:
                r.raise_for_status()
                for part in r.iter_bytes(1 << 20):
                    f.write(part)
        out.append(file)
    return out


def bought(company: np.ndarray, month: np.ndarray, signal: np.ndarray, months: int) -> np.ndarray:
    """For every month the part of the best fifth that was not in it the month before. Rows sorted by company, then month (0, 1, 2 ...)."""
    known = np.flatnonzero(np.isfinite(signal))
    order = known[np.lexsort((signal[known], month[known]))]
    count = np.bincount(month[known], minlength=months)
    place = np.arange(len(order)) - np.repeat(np.cumsum(count) - count, count)
    best = np.zeros(len(signal), dtype=bool)
    best[order] = place >= np.repeat(count, count) * 0.8
    before = np.zeros(len(signal), dtype=bool)
    before[1:] = best[:-1] & (company[1:] == company[:-1]) & (month[1:] == month[:-1] + 1)
    members = np.bincount(month[best], minlength=months)
    new = np.bincount(month[best & ~before], minlength=months)
    out = np.where(members >= FEWEST, new / np.maximum(members, 1), np.nan)
    out[1:][members[:-1] < FEWEST] = np.nan  # nothing to compare with
    out[0] = np.nan
    return out


def held(company: np.ndarray, number: np.ndarray, signal: np.ndarray, months: int, period: int, begin: int) -> np.ndarray:
    """`bought` for a list that is renewed every `period` months, counted from calendar month `begin`. `number`: year x 12 + month - 1."""
    first = int(number.min())
    start = (begin - 1 - first) % period
    on = (number - first) % period == start
    out = np.zeros(months)
    out[start::period] = bought(company[on], (number[on] - first) // period, signal[on], len(out[start::period]))
    return out


def main() -> None:
    subprocess.run([sys.executable, "-m", "pip", "install", "-q", "pyarrow"], check=True)
    import pyarrow.parquet as pq

    folder = Path("/tmp/published")
    folder.mkdir(exist_ok=True)
    doc, ports, firms = download(folder)
    with open(doc, encoding="utf-8-sig") as f:
        doc = {r["Acronym"]: r for r in csv.DictReader(f) if r["Cat.Signal"] == "Predictor" and r["Acronym"] not in LEFT_OUT}
    year = {n: int(r["Year"]) for n, r in doc.items()}
    renewed = {n: (min(int(float(r["Portfolio Period"] or 1)), 12), int(float(r["Start Month"] or 6))) for n, r in doc.items()}
    t = pq.read_table(ports)
    print("columns", t.schema.names, flush=True)
    names, port = np.array(t["signalname"].to_pylist()), np.array(t["port"].to_pylist())
    when = np.array([d.year * 100 + d.month if hasattr(d, "year") else int(str(d)[:7].replace("-", "")) for d in t["date"].to_pylist()])
    result = np.asarray(t["ret"].to_numpy(), dtype=float) / 100
    companies = np.nan_to_num(np.asarray(t["Nlong"].to_numpy(), dtype=float))
    signals = sorted(set(names.tolist()) & set(year))
    last = max(when[port == "05"])
    months = np.array([y * 100 + m for y in range(1963, last // 100 + 1) for m in range(1, 13) if 196307 <= y * 100 + m <= last])
    row, column = {n: k for k, n in enumerate(signals)}, {m: k for k, m in enumerate(months.tolist())}

    def table(which: str, values: np.ndarray) -> np.ndarray:
        out = np.full((len(signals), len(months)), np.nan)
        for k in np.flatnonzero(port == which):
            if names[k] in row and when[k] in column:
                out[row[names[k]], column[when[k]]] = values[k]
        return out

    good, bad, both, size = table("05", result), table("01", result), table("LS", result), table("05", companies)
    ok = np.isfinite(good) & np.isfinite(bad) & np.isfinite(both)
    same = np.abs(good - bad - both)[ok] < 1e-6
    print(f"the fifth called good is the one that is bought: {same.mean():.2%} of {ok.sum():,} months agree", flush=True)
    good[~(size >= FEWEST)] = np.nan

    file = pq.ParquetFile(firms)
    company, stamp = (np.asarray(file.read(columns=[c])[c].to_numpy()).astype(np.int64) for c in ("permno", "yyyymm"))
    order = np.lexsort((stamp, company))
    number = (stamp // 100) * 12 + stamp % 100 - 1
    start = int(number.min())
    company, number = company[order], number[order]
    of_return = np.array([(m // 100) * 12 + m % 100 - 1 - start - 1 for m in months.tolist()])  # a month's trades follow from the signals at the end of the month before
    traded, missing = np.full(good.shape, np.nan), []
    for n in signals:
        if n not in file.schema_arrow.names:
            missing.append(n)
            continue
        values = np.asarray(file.read(columns=[n])[n].to_numpy(), dtype=float)[order]
        b = np.append(held(company, number, values, int(number.max()) - start + 1, *renewed[n]), np.nan)
        inside = (of_return >= 0) & (of_return < len(b) - 1)
        traded[row[n], inside] = b[of_return[inside]]
    own = np.isfinite(traded)[np.isfinite(good)].mean()
    # A new list once a year or an unknown month: the signal's own average so far would hide it, so the dearest signal of the month counts.
    dearest = np.nanmax(traded, axis=0)
    traded = np.where(np.isfinite(traded), traded, dearest)
    np.savez_compressed("/tmp/results/fifths.npz", names=np.array(signals), months=months, gross=good, traded=traded, published=np.array([year[n] for n in signals]))
    print(f"{len(signals)} signals, {months[0]} to {months[-1]}, trading measured for {own:.0%} of the months, no company data for {missing}")
    print("bought anew a month, middle signal:", f"{np.nanmedian(np.nanmean(traded, axis=1)):.0%}, least {np.nanmin(np.nanmean(traded, axis=1)):.0%}, most {np.nanmax(np.nanmean(traded, axis=1)):.0%}")
    for y in (1990, 2000, 2008, 2016, 2025):
        k = int(np.searchsorted(months, y * 100 + 6))
        print(y, "could be hired:", int(((np.array([year[n] for n in signals]) < y) & np.isfinite(good[:, k - 119 : k + 1]).all(axis=1)).sum()))


if __name__ == "__main__":
    main()
