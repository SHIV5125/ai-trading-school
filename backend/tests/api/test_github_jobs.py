from datetime import datetime, timezone

import pytest

from app.api import contest, evolution, github_jobs

NOW = datetime(2027, 2, 10, tzinfo=timezone.utc)


@pytest.mark.parametrize("graded, scored, words", [("2027-02-02", "2027-02-08", ""), ("2027-01-02", "2027-02-08", "evolving brain"), ("2027-02-02", "2027-02-04", "daily contest"),
                                                   ("2027-02-02", None, "")])
def test_old_results_are_reported(monkeypatch, graded, scored, words):
    monkeypatch.setitem(evolution._saved, "value", {"updated": f"{graded}T01:00:00+00:00"})
    monkeypatch.setitem(contest._saved, "value", {"newest": scored})
    said = github_jobs.problem(NOW)
    assert words in said and bool(said) == bool(words)


def test_nothing_known_is_no_alarm(monkeypatch):
    monkeypatch.setitem(evolution._saved, "value", None)
    monkeypatch.setitem(contest._saved, "value", None)
    assert github_jobs.problem(NOW) == ""
