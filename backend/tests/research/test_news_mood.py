import numpy as np

from research import attention, news_mood as m


def line(address, tone="1.5,3,1.5,4.5,20,1", articles=2, themes="ECON_STOCKMARKET;TAX"):
    return "\t".join(["20210103", str(articles), "", themes, "", "", "", tone, "", "x.com", address]) + "\n"


def test_only_whole_names_count_and_broken_lines_do_not():
    rows = ["DATE\tNUMARTS\n", line("https://x.com/Bitcoin-falls"), line("https://x.com/a<UDIV>https://y.com/ethereum-and-btc", "-3,1,4,5,20,1", 1, ""), line("https://x.com/xrpl-shibation"), line("https://x.com/bitcoin", "broken"), "\n"]
    got = dict(zip(m.NAMES, m.count(rows)))
    assert got["BTCUSDT"].tolist() == [3, 0, 7, 7] and got["ETHUSDT"].tolist() == [1, -3, 1, 4]
    assert got["XRPUSDT"][0] == got["SHIBUSDT"][0] == 0 and got["shares"][0] == 4 and got["everything"][0] == 5


def test_mood_is_compared_with_the_four_weeks_before_and_late_files_do_not_count(monkeypatch, tmp_path):
    days = np.arange(attention.FIRST - 5, attention.FIRST + 7 * 10)
    numbers, late = np.zeros((len(days), len(m.NAMES), 4)), np.full(len(days), 7.0)
    numbers[:, :, 0], numbers[:, :, 1] = 10, 10  # tone 1 every day
    week5 = 5 + 35
    numbers[week5:week5 + 7, :, 1] = 30
    numbers[week5 + 7, :, 1], late[week5 + 7] = 1e6, 30
    numbers[:, 1, 1], numbers[week5:week5 + 7, 1, :] = -50, 0  # Ethereum: always bad news, and none at all in week 5
    np.savez(tmp_path / "m.npz", days=days, names=np.array(m.NAMES), numbers=numbers, late=late)
    monday = attention.FIRST + 7 * np.arange(4, 8)
    monkeypatch.setattr(attention, "weeks", lambda: (monday, None, None))
    mood = m.weekly_mood(str(tmp_path / "m.npz"))
    assert np.allclose(mood[1], 0)
    assert np.allclose(mood[0], [0, 2, 1 - (28 * 10 + 7 * 20) / 280 - 0, 1 - (270 + 140) / 270], atol=0.02)
