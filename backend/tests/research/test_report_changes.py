import zipfile

import numpy as np
import pytest

from research import report_changes as r


def test_a_report_counts_from_the_day_after_it_was_filed(monkeypatch, tmp_path):
    np.savez(tmp_path / "report_changes.npz", company=[7, 7, 8], year=[2013, 2014, 2013], shared=[0.9, 0.5, 0.1], words=[1000, 1100, 1600], words_before=[1000, 1000, 1000])
    monkeypatch.setattr(r, "FOLDER", tmp_path / "reports")
    monkeypatch.setattr(r, "filed", lambda: {(7, 2013): np.datetime64("2014-03-03"), (7, 2014): np.datetime64("2015-02-02"), (8, 2013): np.datetime64("2014-03-03")})
    monkeypatch.setattr(r, "numbers", lambda: {"ABC": 7, "XYZ": 8})
    days = np.arange(np.datetime64("2014-01-01"), np.datetime64("2016-01-01"))
    days = days[np.is_busday(days)]
    value = r.signal({"names": ["ABC", "XYZ"], "days": days})
    on = lambda d: value[0, np.searchsorted(days, np.datetime64(d))]
    assert np.isnan(on("2014-03-03")) and on("2014-03-04") == pytest.approx(0.9)
    assert on("2015-02-02") == pytest.approx(0.9) and on("2015-02-03") == pytest.approx(0.5)  # the new report replaces the old one
    assert np.isnan(value[1]).all()  # this text grew by more than half: a part was moved, not rewritten


def test_the_lists_take_a_fifth_out_of_every_group(monkeypatch):
    group = np.repeat(np.arange(25), 10)
    monkeypatch.setattr(r, "groups", lambda m, t: group)
    value = np.tile(np.arange(250.0)[:, None], (1, 30))
    same, changed = r.lists({"first": 0}, value, 22)
    assert len(same) == 2 and all(len(w) == 50 for _, w in same + changed)
    assert set(same[0][1] % 10) == {8, 9} and set(changed[0][1] % 10) == {0, 1}


def test_a_report_belongs_to_the_year_its_business_year_ended_in(monkeypatch, tmp_path):
    """The texts are sorted like that. With the year of filing, a text would be used a year before it was written."""
    rows = [("1", "10-K", "20141231", "20150220", "abc-20141231.xml"),
            ("2", "10-K", "20151231", "20160222", "jnj-20160103.xml"), ("2", "10-K", "20161231", "20170227", "jnj-20170101.xml"),
            ("3", "10-K", "20141231", "20150301", "x-20141231.xml"), ("3", "10-K/A", "20141231", "20150601", "x-20141231.xml"), ("4", "10-Q", "20150331", "20150501", "y-20150331.xml")]
    monkeypatch.setattr(r, "ACCOUNTS", tmp_path)
    monkeypatch.setattr(r, "quarters", lambda *_: ["q"])
    with zipfile.ZipFile(tmp_path / "q.zip", "w") as z:
        z.writestr("sub.txt", "\n".join("\t".join(x) for x in [("cik", "form", "period", "filed", "instance"), *rows]))
    day = np.datetime64
    assert r.filed() == {(1, 2014): day("2015-02-20"), (2, 2016): day("2016-02-22"), (3, 2014): day("2015-06-01")}
    # Company 2 ended a year on 1 January 2017 and the next on 31 December 2017: the text of "2017" may be the later one.


def test_both_texts_must_be_out(monkeypatch, tmp_path):
    np.savez(tmp_path / "report_changes.npz", company=[7], year=[2014], shared=[0.5], words=[1000], words_before=[1000])
    monkeypatch.setattr(r, "FOLDER", tmp_path / "reports")
    monkeypatch.setattr(r, "filed", lambda: {(7, 2013): np.datetime64("2015-04-01"), (7, 2014): np.datetime64("2015-02-02")})  # the older one was corrected later
    monkeypatch.setattr(r, "numbers", lambda: {"ABC": 7})
    days = np.arange(np.datetime64("2015-01-01"), np.datetime64("2015-06-01"))
    value = r.signal({"names": ["ABC"], "days": days})[0]
    assert np.isnan(value[days <= np.datetime64("2015-04-01")]).all() and (value[days > np.datetime64("2015-04-01")] == 0.5).all()
