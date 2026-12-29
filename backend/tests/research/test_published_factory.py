import numpy as np

from research import published_factory as p


def world(n=12, years=16):
    months = np.array([y * 100 + m for y in range(1980, 1980 + years) for m in range(1, 13)])
    luck = np.random.default_rng(3)
    return {"months": months, "market": np.zeros(len(months)), "gross": luck.normal(0, 0.01, (n, len(months))), "traded": np.full((n, len(months)), 0.1), "published": np.full(n, 1970)}


def test_only_published_signals_with_a_full_record_are_hired():
    d = world()
    d["gross"][0] += 0.05  # the best, but published too late
    d["published"][0] = 1992
    d["gross"][1] += 0.04  # good, but one month is missing
    d["gross"][1, 100] = np.nan
    teams = dict(p.trade(d, 199007, 199512, p.COST)[2])
    assert all(0 not in teams[m] and 1 not in teams[m] for m in (199007, 199107, 199207)) and 0 in teams[199307]
    assert len(teams[199007]) == 5  # half of the ten that can be chosen


def test_the_future_changes_nothing():
    d, e = world(), world()
    e["gross"][:, e["months"] > 199206] = 0.5
    a, b = (dict(p.trade(x, 199007, 199512, p.COST)[2]) for x in (d, e))
    assert all((a[m] == b[m]).all() for m in (199007, 199107, 199207)) and list(a[199307]) != list(b[199307])


def test_twins_are_not_hired_twice_and_costs_are_paid():
    d = world()
    d["gross"][2] += 0.05
    d["gross"][3] = d["gross"][2]
    when, mine, teams = p.trade(d, 199007, 199512, p.COST)
    assert all((2 in t) + (3 in t) == 1 for _, t in teams)
    free = p.trade(d, 199007, 199512, 0.0)[1]
    assert when[0] == 199007 and when[-1] == 199512 and np.allclose(free[0] - mine[0], 2 * p.COST * (0.1 + 1))  # the first team is bought new


def test_new_companies_in_the_best_fifth_are_counted():
    from research.published_prepare import bought

    companies, months = 100, 4
    company, month = np.repeat(np.arange(companies), months), np.tile(np.arange(months), companies)
    signal = company.astype(float)  # companies 80 to 99 are the best fifth
    signal[(company == 99) & (month >= 2)] = -1.0  # one leaves, number 79 takes its place
    part = bought(company, month, signal, months)
    assert np.isnan(part[0]) and np.allclose(part[1:], [0, 1 / 20, 0])


def test_blind_teams_are_as_big_as_ours():
    d = world()
    teams = p.trade(d, 199007, 199512, p.COST, np.random.default_rng(1), [3, 2, 4, 1, 2, 3])[2]
    assert [len(t) for _, t in teams] == [3, 2, 4, 1, 2, 3]


def test_a_list_renewed_once_a_year_trades_once_a_year():
    from research.published_prepare import held

    companies, months, first = 100, 30, 1990 * 12 + 2  # from March 1990
    company, number = np.repeat(np.arange(companies), months), np.tile(np.arange(months), companies) + first
    signal = (company + number) % 100.0  # everybody moves one place a month
    part = held(company, number, signal, months, 12, 6)
    junes = np.flatnonzero((np.arange(months) + first) % 12 == 5)
    assert np.isnan(part[junes[0]]) and np.allclose(part[junes[1:]], 12 / 20) and np.allclose(np.delete(part, junes), 0)
