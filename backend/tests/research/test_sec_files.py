import httpx
import pytest

from research import sec_files


def test_quarters():
    assert sec_files.quarters("2014q3", "2015q2") == ["2014q3", "2014q4", "2015q1", "2015q2"]


def test_a_refusal_stops_the_download(monkeypatch, tmp_path):
    answer = httpx.Response(403, content=b"no")
    monkeypatch.setattr(sec_files, "FOLDER", tmp_path / "sec")
    monkeypatch.setattr(sec_files.httpx.Client, "get", lambda *_: answer)
    with pytest.raises(SystemExit, match="403"):
        sec_files.main("2014q1", "2014q1")
    assert not list((tmp_path / "sec").iterdir())
