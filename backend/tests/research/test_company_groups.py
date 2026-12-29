import numpy as np

from research import company_groups as c


def test_the_money_is_equal_again_every_july():
    months = np.array([200005, 200006, 200007, 200008])
    groups = [np.array([[1.0], [0.0], [0.0], [0.5]]), np.array([[0.0], [0.0], [0.0], [0.0]])]
    r = c.team(months, groups, np.array([[0, 0]]), 0.0)[0]
    assert np.allclose(r, [0.5, 0, 0, 0.25])  # August: half the money earns 50%, not two thirds


def test_costs_and_drop():
    months, groups = np.array([200005, 200006]), [np.zeros((2, 1))]
    assert np.allclose(c.team(months, groups, np.array([[0]]), 0.012)[0], -0.001)
    assert np.isclose(c.drop(np.array([0.5, -0.5, 0.2])), 0.5) and np.isclose(c.drop(np.array([-0.1, 0.5])), 0.1)
