import zipfile

import numpy as np
import pytest

from research import fund_holdings as f

Q2, Q3 = np.datetime64("2013-06-30"), np.datetime64("2013-09-30")


def test_last_day_for_reports():
    days = {str(q): str(f.deadline(q)) for q in f.QUARTERS}
    assert len(days) == 18 and days["2013-06-30"] == "2013-08-14" and days["2013-12-31"] == "2014-02-14" and days["2017-09-30"] == "2017-11-14"
    assert days["2014-12-31"] == "2015-02-17" and days["2015-12-31"] == "2016-02-16"  # weekend, then Presidents' Day


def test_only_shares_reported_in_time_count(tmp_path):
    with zipfile.ZipFile(tmp_path / "x.zip", "w") as z:
        z.writestr("SUBMISSION.tsv", "ACCESSION_NUMBER\tFILING_DATE\tSUBMISSIONTYPE\tCIK\tPERIODOFREPORT\n"
                   "a\t14-AUG-2013\t13F-HR\t1\t30-JUN-2013\nb\t15-AUG-2013\t13F-HR\t2\t30-JUN-2013\nc\t01-AUG-2013\t13F-NT\t3\t30-JUN-2013\n")
        z.writestr("INFOTABLE.tsv", "ACCESSION_NUMBER\tCUSIP\tSSHPRNAMTTYPE\tPUTCALL\n"
                   "a\t037833100\tSH\t\na\t037833100\tSH\t\na\t594918104\tSH\tPut\na\t11111111\tPRN\t\na\t2824100\tSH\t\nb\t037833100\tSH\t\n")
    assert f.read(tmp_path / "x.zip") == {Q2: {(1, "03783310"), (1, "00282410")}}  # a zero lost at the front is put back


def test_new_funds_are_no_new_owners_and_new_shares_have_no_signal(monkeypatch):
    monkeypatch.setattr(f, "OWNERS", 1)
    q = lambda pairs: {"fund": np.array([p[0] for p in pairs], np.int32), "number": np.array([p[1] for p in pairs], "S8")}
    before = q([(1, "A"), (2, "A"), (3, "B"), (4, "B"), (1, "C")])
    after = q([(1, "A"), (2, "B"), (3, "B"), (4, "B2"), (9, "A"), (8, "A"), (1, "D")])  # B gets a second number, 8 and 9 report for the first time
    got = f.change(before, after, [["A"], ["B", "B2"], ["C"], ["D"], []])
    assert got[:2].tolist() == pytest.approx([-1 / 4, 1 / 4]) and np.isnan(got[2:]).all()


def test_a_new_share_number_is_no_purchase(monkeypatch):
    monkeypatch.setattr(f, "OWNERS", 1)
    q = lambda *numbers: {"fund": np.arange(4, dtype=np.int32), "number": np.array(numbers, "S8")}
    before, after = q("A", "A", "A2", "C"), q("A2", "A2", "A2", "C")  # a few funds used the new number A2 early
    assert np.isnan(f.change(before, after, [["A", "A2"]])).all() and np.isnan(f.change(before, after, [["A2"]], {"A2"})).all()
    assert f.change(before, after, [["C"]], {"A2"}).tolist() == [0]


def test_short_share_numbers_are_read_right():
    assert f.share_number("037833100") == f.share_number("37833100") == f.share_number("03783310") == "03783310"  # Apple: whole, without its zero, without its check digit
    assert f.share_number("59491810") == f.share_number(" 594918104 ") == "59491810" and f.share_number("2824100") == "00282410"
    assert f.share_number("g0177j108") == f.share_number("G0177J10") == "G0177J10"


def test_a_reused_short_name_is_seen_by_its_price():
    days = np.arange(np.datetime64("2014-01-01"), np.datetime64("2014-12-31"))
    close = np.linspace(100, 150, len(days))
    listed = lambda factor: [[str(days[t]), close[t - 1] * factor] for t in (40, 80, 120)]
    assert not f.another(listed(1), days, close) and f.another(listed(0.8), days, close) and not f.another([], days, close)


def test_a_quarter_counts_from_the_day_after_the_last_day(monkeypatch, tmp_path):
    monkeypatch.setattr(f, "FOLDER", tmp_path)
    monkeypatch.setattr(f, "QUARTERS", [Q2, Q3])
    monkeypatch.setattr(f, "OWNERS", 1)
    (tmp_path / "names").mkdir()
    with zipfile.ZipFile(tmp_path / "names" / "cnsfails201309a.zip", "w") as z:
        z.writestr("x.txt", "SETTLEMENT DATE|CUSIP|SYMBOL|QUANTITY (FAILS)|DESCRIPTION|PRICE\n20130430|037833100|AAPL|5|APPLE|1\n20130903|037833100|AAPL|5|APPLE|1\n20130903|111111111|AAPp|5|OTHER|1\nTrailer\n")
    for quarter, funds in ((Q2, [1]), (Q3, [1, 2])):
        np.savez(tmp_path / f"{quarter}.npz", fund=np.array([*funds, 2], np.int32), number=np.array([b"03783310"] * len(funds) + [b"ZZZZZZZZ"]))
    days = np.arange(np.datetime64("2013-10-01"), np.datetime64("2013-12-31"))
    m = {"names": ["AAPL", "NONE"], "days": days, "close": np.ones((2, len(days)))}
    value = f.signal(m)
    assert np.array_equal(value, f.signal(m), equal_nan=True)  # the second time from the kept list
    on = lambda d: value[0, np.searchsorted(days, np.datetime64(d))]
    assert np.isnan(on("2013-11-14")) and on("2013-11-15") == pytest.approx(0.5) and np.isnan(value[1]).all()
