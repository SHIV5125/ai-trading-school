"""Reads the published accounts (data/sec, from research.sec_files) into one small table: one row per yearly or quarterly report, as first published.

Run from backend: python -m research.accounts        writes data/sec/reports.npz
"""
import io
import zipfile
from concurrent.futures import ProcessPoolExecutor

import numpy as np

from research.sec_files import FOLDER

FILE = FOLDER / "reports.npz"
# What we want, and the names companies use for it, best first.
AT_THE_END = {  # on the last day of the period
    "assets": ("Assets",),
    "equity": ("StockholdersEquity", "StockholdersEquityIncludingPortionAttributableToNoncontrollingInterest"),
    "debt": ("LongTermDebt", "LongTermDebtNoncurrent"),
    "cash": ("CashAndCashEquivalentsAtCarryingValue", "CashCashEquivalentsRestrictedCashAndRestrictedCashEquivalents"),
    "shares at the end": ("CommonStockSharesOutstanding",),
}
DURING = {  # over the period
    "income": ("NetIncomeLoss", "ProfitLoss"),
    "sales": ("Revenues", "RevenueFromContractWithCustomerExcludingAssessedTax", "SalesRevenueNet", "RevenueFromContractWithCustomerIncludingAssessedTax", "SalesRevenueGoodsNet"),
    "gross": ("GrossProfit",),
    "costs": ("CostOfRevenue", "CostOfGoodsAndServicesSold", "CostOfGoodsSold"),
    "operating cash": ("NetCashProvidedByUsedInOperatingActivities", "NetCashProvidedByUsedInOperatingActivitiesContinuingOperations"),
    "investments": ("PaymentsToAcquirePropertyPlantAndEquipment",),
    "research": ("ResearchAndDevelopmentExpense",),
    "bought back": ("PaymentsForRepurchaseOfCommonStock",),
    "dividends": ("PaymentsOfDividendsCommonStock", "PaymentsOfDividends"),
    "shares": ("WeightedAverageNumberOfDilutedSharesOutstanding", "WeightedAverageNumberOfSharesOutstandingBasic"),
}
# Every number over a period is kept four times: since the start of the financial year and for the last quarter alone, now and a year earlier.
COLUMNS = [*AT_THE_END, *(f"{n}|{when}" for n in DURING for when in ("year", "year before", "quarter", "quarter before"))]
WANTED = {tag: (n, place) for table in (AT_THE_END, DURING) for n, tags in table.items() for place, tag in enumerate(tags)}


def year_before(date: str) -> str:
    """The same month end a year earlier. The SEC rounds all dates to month ends."""
    return f"{int(date[:4]) - 1}{'0228' if date[4:] == '0229' else date[4:]}"


def same_day(a: str, b: str) -> bool:
    return a == b or (a[:6] == b[:6] and a[4:6] == "02")


def lines(archive: zipfile.ZipFile, name: str):
    return io.TextIOWrapper(archive.open(name), encoding="utf-8", errors="replace")


def read(path) -> tuple[list[tuple], np.ndarray]:
    """All yearly and quarterly reports of one file: (company, symbol, business, form, end of the period, published), and their numbers."""
    with zipfile.ZipFile(path) as archive:
        table = lines(archive, "sub.txt")
        head = next(table).rstrip("\n").split("\t")
        reports, about = {}, []
        for line in table:
            r = dict(zip(head, line.rstrip("\n").split("\t")))
            if r["form"] in ("10-K", "10-Q") and r["period"] and "-" in r["instance"]:
                reports[r["adsh"]] = (len(about), r["period"], year_before(r["period"]), 4 if r["form"] == "10-K" else 0)
                about.append((int(r["cik"]), r["instance"].split("-")[0].upper()[:12], int(r["sic"] or 0), r["form"], r["period"], r["accepted"][:19]))
        numbers, rank, length = (np.full((len(about), len(COLUMNS)), v) for v in (np.nan, 99.0, 0.0))
        column = {n: k for k, n in enumerate(COLUMNS)}
        table = lines(archive, "num.txt")
        where = {n: k for k, n in enumerate(next(table).rstrip("\n").split("\t"))}
        date, quarters, unit, coreg, value = (where[n] for n in ("ddate", "qtrs", "uom", "coreg", "value"))
        parts = where.get("segments")
        for line in table:
            adsh, tag, rest = line.split("\t", 2)
            if tag not in WANTED or adsh not in reports:
                continue
            c = line.rstrip("\n").split("\t")
            if c[coreg] or (parts is not None and c[parts]) or not c[value] or c[unit] not in ("USD", "shares"):
                continue
            (row, end, earlier, yearly), (name, place), q = reports[adsh], WANTED[tag], int(c[quarters])
            now, then = same_day(c[date], end), same_day(c[date], earlier)
            if name in AT_THE_END:
                places = [(name, 0)] if q == 0 and now else []
            else:
                places = [(f"{name}|quarter{'' if now else ' before'}", 0)] if q == 1 and (now or then) else []
                if (now or then) and (q == 4 if yearly else 1 <= q <= 3):
                    places.append((f"{name}|year{'' if now else ' before'}", q))
            for key, long in places:
                k = column[key]
                if (place, -long) < (rank[row, k], -length[row, k]):  # the best name first, then the longest period
                    numbers[row, k], rank[row, k], length[row, k] = float(c[value]), place, long
    return about, numbers


def main() -> None:
    files = sorted(FOLDER.glob("20??q?.zip"))
    with ProcessPoolExecutor(3) as pool:
        parts = list(pool.map(read, files))
    about = [a for part, _ in parts for a in part]
    company, symbol, business, form, end, published = zip(*about)
    np.savez_compressed(FILE, company=np.array(company), symbol=np.array(symbol), business=np.array(business), yearly=np.array(form) == "10-K", end=np.array(end),
                        published=np.array([p.replace(" ", "T") for p in published], dtype="datetime64[s]"), columns=np.array(COLUMNS), numbers=np.concatenate([n for _, n in parts]))
    print(f"{len(about):,} reports of {len(set(company)):,} companies from {len(files)} files, published {min(published)[:10]} to {max(published)[:10]}")


if __name__ == "__main__":
    main()
