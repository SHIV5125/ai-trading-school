"""Signals from published company accounts, and one question before any plan: would a real skill be noticed in the years we have?

Run from backend: python -W ignore -m research.account_signals
Prints how much the monthly scores of each signal jump around. It never prints their average: that would show which signals worked.
"""
import numpy as np

from research.accounts import AT_THE_END, DURING, FILE
from research.big_learner import before, window

PRICES = [FILE.parents[1] / "shares_us" / n for n in ("raw.npz", "raw_new.npz")]  # April 2014 to March 2018, October 2024 to today
NOT_BOOKED = [("SLM", "2014-05-01"), ("NYLD", "2015-05-15"), ("AWI", "2016-04-04"), ("LMCA", "2016-04-18"), ("PNK", "2016-04-29"), ("HTZ", "2016-07-01"),
              ("ASH", "2017-05-15")]  # a part of the company was handed out or shares were changed, and the price list does not say so
NO_COMPANIES = (6221, 6770)  # funds of raw materials, and empty shells looking for a company to buy
OLDEST = 200  # days after which a report no longer counts as known
SIGNALS = ("profit to price", "book to price", "sales to price", "cash to price", "gross profit", "profit", "paper profit", "growth of assets", "growth of sales",
           "new shares", "research to price", "paid to owners", "profit jump", "debt", "cash held")


def last_year(reports: dict) -> dict[str, np.ndarray]:
    """For every report the twelve months up to its end, using only reports of the same company published by then, and the balance of a year earlier.

    A quarterly report counts since the start of the financial year, so: last full year + this year so far - the same part of last year."""
    column = {n: k for k, n in enumerate(reports["columns"].tolist())}
    x, end = reports["numbers"], np.array([f"{e[:4]}-{e[4:6]}" for e in reports["end"].tolist()], dtype="datetime64[M]").astype(int)
    out = {n: x[:, column[n]].copy() for n in AT_THE_END} | {n: np.full(len(x), np.nan) for n in DURING} | {f"{n} a year ago": np.full(len(x), np.nan) for n in ("assets", "sales", "shares")}
    order = np.lexsort((reports["published"], reports["company"]))
    groups = np.split(order, np.flatnonzero(np.diff(reports["company"][order])) + 1)
    for rows in groups:
        for place, r in enumerate(rows):
            earlier = rows[:place]
            full = [e for e in earlier if reports["yearly"][e] and 0 < end[r] - end[e] < 12]
            ago = [e for e in earlier if 11 <= end[r] - end[e] <= 13]
            for n in DURING:
                year, then = x[r, column[f"{n}|year"]], x[r, column[f"{n}|year before"]]
                if n == "shares":
                    quarter = x[r, column["shares|quarter"]]
                    out[n][r] = quarter if quarter > 0 else year
                elif reports["yearly"][r]:
                    out[n][r] = year
                elif full:
                    out[n][r] = x[full[-1], column[f"{n}|year"]] + year - then
            if ago:
                for n in ("assets", "sales", "shares"):
                    out[f"{n} a year ago"][r] = out[n][ago[-1]]
    out["profit jump"] = x[:, column["income|quarter"]] - x[:, column["income|quarter before"]]
    return out


def signals(a: dict[str, np.ndarray], value: np.ndarray, split: np.ndarray) -> dict[str, np.ndarray]:
    """`value`: what the whole company costs. `split`: how many shares one share of a year ago has become."""
    known = lambda v: np.where(np.isfinite(v), v, 0.0)
    gross = np.where(np.isfinite(a["gross"]), a["gross"], a["sales"] - a["costs"])
    ratio = lambda top, bottom: np.where(bottom > 0, top / np.where(bottom > 0, bottom, 1), np.nan)
    return dict(zip(SIGNALS, (
        ratio(a["income"], value), ratio(a["equity"], value), ratio(a["sales"], value), ratio(a["operating cash"], value), ratio(gross, a["assets"]), ratio(a["income"], a["assets"]),
        ratio(a["income"] - a["operating cash"], a["assets"]), ratio(a["assets"], a["assets a year ago"]), ratio(a["sales"], a["sales a year ago"]),
        ratio(a["shares"], a["shares a year ago"] * split), ratio(a["research"], value), ratio(known(a["bought back"]) + known(a["dividends"]), value),
        ratio(a["profit jump"], value), ratio(a["debt"], a["assets"]), ratio(a["cash"], a["assets"]))))


def prices(file, wanted: set[str]) -> dict:
    """`wanted`: names that ever published a report, everything else (funds, options on shares) is left out."""
    with np.load(file) as z:
        all_names = z["Symbol__names"].tolist()
        names = [n for n in all_names if n in wanted]
        place = np.full(len(all_names), -1)
        place[[k for k, n in enumerate(all_names) if n in wanted]] = np.arange(len(names))
        kept = place[z["Symbol"]] >= 0
        first = z["TrustedFrom"].astype("datetime64[D]")
        z = {k: z[k][kept] for k in ("Symbol", "TradeDate", "Close", "Volume", "SplitRatio", "Dividend")}
    z["Symbol"] = place[z["Symbol"]]
    day = z["TradeDate"].astype("datetime64[D]")
    _, place, count = np.unique(day, return_inverse=True, return_counts=True)
    real = count[place] >= 500  # a few stray rows on holidays are no trading days
    days, t = np.unique(day[real], return_inverse=True)

    def table(key: str, empty: float) -> np.ndarray:
        out = np.full((len(names), len(days)), empty)
        out[z["Symbol"][real], t] = z[key][real]
        return out

    close, volume, split, paid = table("Close", np.nan), table("Volume", np.nan), table("SplitRatio", 1.0), table("Dividend", 0.0)
    close[close <= 0] = np.nan
    old = before(close, 1)
    jump, by = np.log((close + paid) / old), np.log(split)
    split[(np.abs(by) > 0.2) & (np.abs(jump) < np.abs(jump + by))] = 1  # a split that the price never made
    paid[(split == 1) & (paid > 0.05 * old) & (close > old - paid / 3)] = 0  # a payment that the price never felt
    move = (close + paid) * split / old
    for name, when in NOT_BOOKED:
        if name in names and days[0] <= np.datetime64(when) <= days[-1]:
            move[names.index(name), np.searchsorted(days, np.datetime64(when))] = 1
    move[(move > 3) | (move < 0.02)] = np.nan  # the same name taken over by another company
    move = np.log(move)
    money = np.nan_to_num(window(close * volume, 63, np.mean))
    usable = np.isfinite(window(move, 63, np.sum)) & (money > 2e6) & (np.nan_to_num(close) > 5)
    return {"money": money, "names": names, "days": days, "close": close, "splits": np.cumprod(split, axis=1), "sum": np.where(np.isfinite(move), move, 0).cumsum(axis=1), "usable": usable,
            "first": int(np.searchsorted(days, first))}


def names_of(reports: dict, names: list[str]) -> np.ndarray:
    """The row in the price table for every report, -1 if there is none. A company's other names count when this one has no prices."""
    row = {n: k for k, n in enumerate(names)}
    own = np.array([row.get(s, -1) for s in reports["symbol"].tolist()])
    other = {c: r for c, r in zip(reports["company"].tolist(), own.tolist()) if r >= 0}
    return np.array([r if r >= 0 else other.get(c, -1) for c, r in zip(reports["company"].tolist(), own.tolist())])


def on_day(t: int, m: dict, reports: dict, row: np.ndarray, a: dict) -> tuple[np.ndarray, dict[str, np.ndarray]]:
    """The companies that could be bought on day t and their signals. Only reports published before that day count."""
    day = m["days"][t]
    ok = np.flatnonzero((row >= 0) & (reports["published"] < day.astype("datetime64[s]")) & (reports["published"] >= (day - np.timedelta64(OLDEST, "D")).astype("datetime64[s]")))
    ok = ok[np.argsort(reports["published"][ok], kind="stable")]
    latest = np.full(len(m["names"]), -1)
    latest[row[ok]] = ok  # the newest one stays
    who = np.flatnonzero(m["usable"][:, t] & (latest >= 0))
    r = latest[who]
    end = np.array([f"{e[:4]}-{e[4:6]}" for e in reports["end"][r].tolist()], dtype="datetime64[M]")
    since = np.clip(np.searchsorted(m["days"], (end + np.timedelta64(1, "M")).astype("datetime64[D]")) - 1, 0, t)
    year = np.clip(since - 252, 0, t)
    shares = a["shares"][r] * m["splits"][who, t] / m["splits"][who, since]
    return who, signals({n: v[r] for n, v in a.items()}, m["close"][who, t] * shares, m["splits"][who, since] / m["splits"][who, year])


def link(x: np.ndarray, y: np.ndarray) -> float:
    ok = np.isfinite(x) & np.isfinite(y)
    place = lambda v: np.argsort(np.argsort(v)).astype(float)
    return float(np.corrcoef(place(x[ok]), place(y[ok]))[0, 1]) if ok.sum() >= 200 else np.nan


def main() -> None:
    with np.load(FILE) as z:
        reports = {k: z[k] for k in z.files}
    company = ~np.isin(reports["business"], NO_COMPANIES)
    reports = {k: v if k == "columns" else v[company] for k, v in reports.items()}
    a, wanted = last_year(reports), set(reports["symbol"].tolist())
    markets = [prices(f, wanted) for f in PRICES]
    rows = [names_of(reports, m["names"]) for m in markets]
    for hold in (21, 63):
        scores, known, periods = [], [], []
        for m, row in zip(markets, rows):
            count, mine = [], []
            for t in range(m["first"], len(m["days"]) - hold - 1, hold):
                who, s = on_day(t, m, reports, row, a)
                future = m["sum"][who, t + 1 + hold] - m["sum"][who, t + 1]
                mine.append([link(v, future) for v in s.values()])
                known.append([np.isfinite(v).mean() for v in s.values()])
                count.append(len(who) / m["usable"][:, t].sum())
            scores.append(np.array(mine))
            periods.append(f"{len(mine)} periods from {m['days'][m['first']]}, {len(who)} companies at the end, {np.mean(count):.0%} have a report")
        spread = np.sqrt(np.nanmean([np.nanvar(x, axis=0, ddof=1) for x in scores], axis=0))
        need = 3 * spread / sum(map(len, scores)) ** 0.5
        print(f"held {hold} days: " + " | ".join(periods))
        print("  " + "; ".join(f"{n} {spread[k]:.3f}/{need[k]:.3f} ({np.mean(known, axis=0)[k]:.0%})" for k, n in enumerate(SIGNALS)))
    print("each signal: spread / skill needed for t above 3 (share of companies that publish it)")


if __name__ == "__main__":
    main()
