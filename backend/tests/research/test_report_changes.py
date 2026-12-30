import numpy as np
import pytest

from research import report_changes as r


def test_a_report_counts_from_the_day_after_it_was_filed(monkeypatch, tmp_path):
    np.savez(tmp_path / "report_changes.npz", company=[7, 7], year=[2014, 2015], cosine=[0.9, 0.5])
    monkeypatch.setattr(r, "FOLDER", tmp_path / "reports")
    monkeypatch.setattr(r, "filed", lambda: {(7, 2014): np.datetime64("2014-03-03"), (7, 2015): np.datetime64("2015-02-02")})
    monkeypatch.setattr(r, "numbers", lambda: {"ABC": 7})
    days = np.arange(np.datetime64("2014-01-01"), np.datetime64("2016-01-01"))
    days = days[np.is_busday(days)]
    value = r.signal({"names": ["ABC", "XYZ"], "days": days})
    on = lambda d: value[0, np.searchsorted(days, np.datetime64(d))]
    assert np.isnan(on("2014-03-03")) and on("2014-03-04") == pytest.approx(0.9)
    assert on("2015-02-02") == pytest.approx(0.9) and on("2015-02-03") == pytest.approx(0.5)  # the new report replaces the old one
    assert np.isnan(value[1]).all()


def test_the_lists_take_a_fifth_out_of_every_group(monkeypatch):
    group = np.repeat(np.arange(25), 10)
    monkeypatch.setattr(r, "groups", lambda m, t: group)
    value = np.tile(np.arange(250.0)[:, None], (1, 30))
    same, changed = r.lists({"first": 0}, value, 22)
    assert len(same) == 2 and all(len(w) == 50 for _, w in same + changed)
    assert set(same[0][1] % 10) == {8, 9} and set(changed[0][1] % 10) == {0, 1}
