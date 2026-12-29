import pytest

from research import sec_files


def test_quarters():
    assert sec_files.quarters("2014q3", "2015q2") == ["2014q3", "2014q4", "2015q1", "2015q2"]


def test_nothing_is_asked_without_a_contact(monkeypatch):
    monkeypatch.delenv("SEC_CONTACT", raising=False)
    monkeypatch.setattr(sec_files.httpx, "Client", lambda **_: pytest.fail("asked the SEC without a contact"))
    with pytest.raises(SystemExit, match="SEC_CONTACT"):
        sec_files.main("2014q1", "2014q1")
