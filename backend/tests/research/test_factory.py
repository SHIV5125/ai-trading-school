import numpy as np
import pytest

from research import factory as f


@pytest.fixture(scope="module")
def small():
    rng, shape = np.random.default_rng(1), (60, 25)
    use = rng.random(shape) < 0.95
    world = f.World(use, use & (rng.random(shape) < 0.9), rng.random(shape) < 0.97, rng.normal(0, 0.05, shape))
    return world, rng.uniform(-0.5, 0.5, (3, *shape)).astype(np.float32)


def slow(world, table, recipe, group, hold, form):
    """The same trader written the simple way."""
    (a, b, sign), days, coins = recipe, *world.use.shape
    allowed = (world.use, world.big)[group]
    wishes, had, profit, traded = [], np.zeros(coins), [], []
    for t in range(days):
        best, worst, everything = np.zeros((3, coins))
        rows = np.flatnonzero(allowed[t])
        if len(rows) >= 20:
            order = rows[np.argsort(table[a, t, rows].astype(float) + sign * table[b, t, rows].astype(float), kind="stable")]
            picks = min(20, len(rows) // 4)
            best[order[-picks:]] = worst[order[:picks]] = 0.5 / picks
            everything[rows] = 0.5 / len(rows)
        wishes.append((best - worst, worst - best, best - everything, worst - everything)[form])
        want = np.where(world.can[t], np.sum(wishes[-hold:], axis=0) / hold, 0)
        profit.append((want * world.gain[t]).sum())
        traded.append(np.abs(want - had).sum())
        had = want * (1 + world.gain[t])
    return np.array(profit), np.array(traded)


def test_the_fast_way_equals_the_simple_way(small):
    world, table = small
    recipe = f.recipes(3)
    assert len(recipe) == 3 + 3 * 2
    profit, traded = f.run_all(table, *world, recipe, np.array(f.HOLDS), 20, 20)
    n = 0
    for r in recipe:
        for group in (0, 1):
            for hold in f.HOLDS:
                for form in range(4):
                    p, t = slow(world, table, r, group, hold, form)
                    assert np.allclose(profit[n], p, atol=1e-5) and np.allclose(traded[n], t, atol=1e-5)
                    n += 1
    assert n == len(profit)


def test_there_are_31104_traders():
    assert len(f.recipes(36)) * 2 * len(f.HOLDS) * f.FORMS == 31104


def test_hiring_never_sees_the_future():
    net = np.random.default_rng(2).normal(0, 0.01, (200, 300)).astype(np.float32)
    other = net.copy()
    other[:, 199:] = 5  # decided on day 199 or later: not known yet at the close of day 200
    assert f.hire(net, 200)[0].tolist() == f.hire(other, 200)[0].tolist()


def test_the_best_are_hired_but_no_copies():
    net = np.random.default_rng(3).normal(0, 0.01, (100, 400)).astype(np.float32)
    net[7] += 0.01
    net[8] = net[7] * 1.5
    team, share = f.hire(net, 400)
    assert len({7, 8} & set(team.tolist())) == 1 and team[0] in (7, 8)
    assert share.sum() == pytest.approx(1) and len(team) <= f.TEAM


def test_changing_the_team_costs_on_both_sides():
    net = np.zeros((3, 10), np.float32)
    teams = [(0, np.array([0]), np.array([1.0])), (5, np.array([1, 2]), np.array([0.5, 0.5]))]
    daily = f.follow(teams, net, 0.01)
    assert daily[0] == pytest.approx(-0.01) and daily[5] == pytest.approx(-0.02) and daily.sum() == pytest.approx(-0.03)
