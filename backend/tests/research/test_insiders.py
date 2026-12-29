import zipfile

import numpy as np

from research import insiders as i


def test_symbols_and_dates():
    assert [i.symbol(s) for s in ("NYSE: brk.b", "BRK_B", "(AAPL)", "rndy ")] == ["BRK-B", "BRK-B", "AAPL", "RNDY"]
    assert i.date("30-MAY-2014") == np.datetime64("2014-05-30") and np.isnat(i.date(""))


def test_only_real_purchases_by_bosses_are_read(tmp_path):
    sub = ["ACCESSION_NUMBER\tFILING_DATE\tDOCUMENT_TYPE\tISSUERNAME\tISSUERTRADINGSYMBOL"]
    own, trades = ["ACCESSION_NUMBER\tRPTOWNERCIK\tRPTOWNER_RELATIONSHIP"], ["ACCESSION_NUMBER\tSECURITY_TITLE\tTRANS_DATE\tTRANS_CODE\tTRANS_SHARES\tTRANS_PRICEPERSHARE\tTRANS_ACQUIRED_DISP_CD"]
    for a, kind, company, relation, title, code, side in (("ok", "4", "Good Inc", "Director", "Common Stock", "P", "A"), ("corrected", "4/A", "Good Inc", "Director", "Common Stock", "P", "A"),
                                                          ("sale", "4", "Good Inc", "Officer", "Common Stock", "S", "D"), ("owner", "4", "Good Inc", "TenPercentOwner", "Common Stock", "P", "A"),
                                                          ("preferred", "4", "Good Inc", "Officer", "Preferred Stock", "P", "A"), ("fund", "4", "Muni Fund", "Director", "Common Stock", "P", "A")):
        sub.append(f"{a}\t30-MAY-2014\t{kind}\t{company}\tgood")
        own.append(f"{a}\t77\t{relation}")
        trades += [f"{a}\t{title}\t28-MAY-2014\t{code}\t100\t10\t{side}", f"{a}\t{title}\t28-MAY-2014\t{code}\t300\t14\t{side}"]
    with zipfile.ZipFile(tmp_path / "q.zip", "w") as z:
        for name, lines in (("SUBMISSION.tsv", sub), ("REPORTINGOWNER.tsv", own), ("NONDERIV_TRANS.tsv", trades)):
            z.writestr(name, "\n".join(lines))
    found, companies = i.read(tmp_path / "q.zip")
    assert found == [("GOOD", np.datetime64("2014-05-30"), np.datetime64("2014-05-28"), 77, 5200.0, 13.0, "ok")] and companies == {"GOOD"}


def market(companies=100, days=400):
    luck = np.random.default_rng(2)
    return {"names": list(range(companies)), "days": np.arange(days), "first": 300, "usable": np.ones((companies, days), dtype=bool), "money": np.tile(np.arange(companies)[:, None], (1, days)) * 1.0,
            "sum": luck.normal(0, 0.01, (companies, days)).cumsum(axis=1), "purchases": np.array([[5, 301, 1], [5, 310, 1], [6, 301, 1], [6, 302, 2], [7, 322, 1]])}


def test_a_purchase_counts_from_the_day_after_the_report_for_63_days():
    m = market()
    one, two = ({t: w.tolist() for t, w in i.lists(m, people, 379)} for people in (1, 2))
    assert one == {300: [], 321: [5, 6], 342: [5, 6, 7], 363: [5, 6, 7]}
    assert two[321] == [6] and two[363] == [6]
    assert dict(i.lists(m, 1, 400))[384].tolist() == [7]


def test_results_costs_and_doubles():
    m = market()
    held = i.lists(m, 1, 379)
    r = i.follow(m, held)
    month = lambda c, t: np.exp(m["sum"][c, t + 21] - m["sum"][c, t]) - 1
    assert np.isclose(r["mine"][1], (month(5, 321) + month(6, 321)) / 2) and np.isclose(r["all"][1], month(np.arange(100), 321).mean())
    assert r["mine"][0] == 0 and np.isclose(r["traded"][1], 1) and 0.6 < r["traded"][2] < 0.75  # a third moves to the third company: sold and bought
    doubles = i.blind(m, held, np.random.default_rng(0))
    assert [len(w) for _, w in doubles] == [0, 2, 3, 3] and set(doubles[1][1]) <= set(doubles[2][1])
    g = i.groups(m, 321)
    assert sorted(g[doubles[1][1]]) == sorted(g[[5, 6]])
