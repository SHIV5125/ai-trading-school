import numpy as np

from research import listings as l


def rows(**more):
    d = {"apply": np.array(["2015-01-05", "2015-01-06"], dtype="datetime64[D]"), "list": np.array(["2015-01-15", "2015-02-15"], dtype="datetime64[D]"),
         "issue": np.array([100.0, 100.0]), "open": np.array([150.0, 80.0]), "close": np.array([140.0, 70.0]), "asked": np.array([10.0, 0.5]), "lot": np.array([100.0, 100.0])}
    return d | more


def test_winners_get_little_of_the_good_and_all_of_the_bad():
    e = l.expected(rows())
    assert np.allclose(e, [(5000 - 0.0015 * 15000 - 40) / 10, -2000 - 0.0015 * 8000 - 40])
    assert np.allclose(l.expected(rows(), halved=True), [e[0] / 2, e[1]])


def test_unknown_requests_never_help():
    e = l.expected(rows(asked=np.array([np.nan, np.nan])))
    assert e[0] == 0 and e[1] < -2000


def test_blocked_money_and_dates():
    assert l.most_blocked(rows()) == 20000
    assert l.day("24-Dec-2026") == np.datetime64("2026-12-24") and np.isnat(l.day(""))
    assert l.short("Sagar Defence Engineering Ltd.") == l.short("Sagar Defence Engineering Limited IPO")
