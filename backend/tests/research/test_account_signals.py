import numpy as np

from research import account_signals as s
from research.accounts import COLUMNS


def reports(rows):
    numbers = np.full((len(rows), len(COLUMNS)), np.nan)
    for k, (*_, values) in enumerate(rows):
        for n, v in values.items():
            numbers[k, COLUMNS.index(n)] = v
    return {"company": np.array([r[0] for r in rows]), "symbol": np.array([r[1] for r in rows]), "yearly": np.array([r[2] for r in rows]), "end": np.array([r[3] for r in rows]),
            "published": np.array([r[4] for r in rows], dtype="datetime64[s]"), "columns": np.array(COLUMNS), "numbers": numbers}


ROWS = [(1, "OLD", True, "20131231", "2014-02-20T17:00:00", {"income|year": 100, "assets": 900, "shares|year": 10}),
        (1, "NEW", False, "20140331", "2014-05-01T17:00:00", {"income|year": 30, "income|year before": 20, "assets": 1000, "shares|quarter": 11}),
        (1, "NEW", True, "20141231", "2015-02-20T17:00:00", {"income|year": 150, "assets": 1200, "shares|year": 12})]


def test_the_last_twelve_months():
    a = s.last_year(reports(ROWS))
    assert a["income"].tolist() == [100, 110, 150] and a["shares"].tolist() == [10, 11, 12]
    assert np.isnan(a["assets a year ago"][:2]).all() and a["assets a year ago"][2] == 900


def test_a_changed_name_is_found():
    assert s.names_of(reports(ROWS), ["ABC", "NEW"]).tolist() == [1, 1, 1]


def test_a_report_counts_only_from_the_day_after_and_splits_are_followed():
    days = np.arange("2013-12-01", "2014-07-01", dtype="datetime64[D]")
    r = reports(ROWS)
    splits = np.ones((1, len(days)))
    splits[0, days >= np.datetime64("2014-04-15")] = 2  # one share became two
    m = {"names": ["NEW"], "days": days, "usable": np.ones((1, len(days)), dtype=bool), "splits": splits, "close": np.where(splits == 2, 5.0, 10.0)}
    row, a = s.names_of(r, m["names"]), s.last_year(r)
    on = lambda d: s.on_day(int(np.searchsorted(days, np.datetime64(d))), m, r, row, a)[1]["profit to price"]
    assert on("2014-02-20").size == 0  # published in the evening of that day
    assert np.allclose(on("2014-02-21"), 100 / (10 * 10)) and np.allclose(on("2014-05-01"), 100 / (10 * 10))  # twice the shares, half the price
    assert np.allclose(on("2014-05-02"), 110 / (5 * 11 * 2))
