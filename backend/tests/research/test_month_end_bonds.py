from research import month_end_bonds as b


def test_a_bond_gains_when_the_yield_falls():
    assert b.price(4, 4) == 1
    assert abs(b.price(4, 3) - 1.0858) < 0.0001  # 10 years, 1 point lower: about 8.6%
    assert b.price(4, 5) < 1 and abs(b.price(1, 0) - 1.1) < 1e-9


def test_only_the_last_three_days_of_a_month_count(monkeypatch):
    from datetime import date, timedelta
    days = [date(2020, 1, 1) + timedelta(n) for n in range(121)]
    monkeypatch.setattr(b, "yields", lambda _: [(d, 3.0 if (d + timedelta(1)).month == d.month else 2.9) for d in days])  # falls on the last day of every month
    found = b.months("x")
    assert list(found) == [(2020, 2), (2020, 3)]
    assert all(abs(end - 0.0086) < 0.0001 for end, _ in found.values()) and all(usual <= 0 for _, usual in found.values())
