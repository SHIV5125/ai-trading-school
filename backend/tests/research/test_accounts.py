import zipfile

import numpy as np

from research import accounts


def test_a_report_is_read_as_it_was_published(tmp_path):
    sub = "adsh\tcik\tsic\tform\tperiod\taccepted\tinstance\nA\t7\t100\t10-Q\t20140630\t2014-08-01 16:30:00.0\tabc-20140630.xml\nB\t8\t100\t8-K\t20140630\t2014-08-01 16:30:00.0\txyz-20140630.xml\n"
    rows = [("A", "Assets", "20140630", 0, "USD", "", "", 500), ("A", "Assets", "20131231", 0, "USD", "", "", 400),  # last year's end is not the end of this period
            ("A", "Assets", "20140630", 0, "USD", "Part=West;", "", 99), ("A", "NetIncomeLoss", "20140630", 2, "USD", "", "", 30), ("A", "NetIncomeLoss", "20140630", 1, "USD", "", "", 20),
            ("A", "NetIncomeLoss", "20130630", 2, "USD", "", "", 25), ("A", "NetIncomeLoss", "20130630", 1, "USD", "", "", 11), ("A", "ProfitLoss", "20140630", 2, "USD", "", "", 77),
            ("A", "SalesRevenueNet", "20140630", 2, "USD", "", "", 300), ("A", "Revenues", "20140630", 2, "USD", "", "", 310), ("B", "Assets", "20140630", 0, "USD", "", "", 1)]
    num = "adsh\ttag\tversion\tddate\tqtrs\tuom\tsegments\tcoreg\tvalue\tfootnote\n" + "".join(f"{a}\t{t}\tus\t{d}\t{q}\t{u}\t{s}\t{c}\t{v}\t\n" for a, t, d, q, u, s, c, v in rows)
    with zipfile.ZipFile(tmp_path / "2014q3.zip", "w") as z:
        z.writestr("sub.txt", sub)
        z.writestr("num.txt", num)
    about, numbers = accounts.read(tmp_path / "2014q3.zip")
    got = dict(zip(accounts.COLUMNS, numbers[0]))
    assert about == [(7, "ABC", 100, "10-Q", "20140630", "2014-08-01 16:30:00")]
    assert (got["assets"], got["income|year"], got["income|year before"], got["income|quarter"], got["income|quarter before"], got["sales|year"]) == (500, 30, 25, 20, 11, 310)
    assert np.isnan(got["equity"])


def test_leap_years():
    assert accounts.year_before("20160229") == "20150228" and accounts.same_day("20160229", "20160228") and not accounts.same_day("20160331", "20160330")
