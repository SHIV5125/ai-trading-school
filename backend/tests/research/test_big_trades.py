import numpy as np

from research import big_trades as b


def test_one_order_that_eats_several_offers_counts_as_one():
    time, side = np.array([1, 5, 5, 5, 9]), np.array([1, 1, 1, -1, 1])
    found = b.biggest(np.ones(5), np.array([10.0, 20, 30, 40, 5]), time, side)
    assert [1.0, 1.0, 10.0] in found.tolist() and [5.0, 1.0, 50.0] in found.tolist() and [5.0, -1.0, 40.0] in found.tolist()


def test_price_of_every_minute():
    p = b.minutes(np.array([7.0, 8.0]), np.array([30_000, 130_000]), 0)
    assert p[0] == 7 and p[1] == 7 and p[2] == 8 and p[-1] == 8


def made_up(jump: float):
    """40 days; on every day from the 31st on a very big purchase at noon, after which the price jumps by `jump` within 15 minutes and rises 2% in the next hours."""
    days = np.arange(np.datetime64("2022-12-01"), np.datetime64("2023-01-10"))
    orders, prices = np.full((2, 40, b.KEEP, 3), np.nan), np.full((2, 40, 1440), 100.0)
    for d in range(40):
        noon = days[d].astype("datetime64[ms]").astype(np.int64) + 720 * 60_000
        orders[:, d, 0] = (noon, 1, 5e6 if d >= 30 else 1e6)
        if d >= 30:
            prices[:, d, 721:] = 100 * (1 + jump)
            prices[:, d, 800:1000] = 100 * (1 + jump) * 1.02
    return days, orders, prices


def test_only_a_purchase_that_the_price_follows_is_bought():
    x = b.trades(*made_up(0.01), b.RULES["big buy, price follows"], 240)
    assert len(x) == 20 and np.allclose(x[:, 2], 0.02)
    assert len(b.trades(*made_up(-0.01), b.RULES["big buy, price follows"], 240)) == 0


def test_the_limit_is_known_before():
    days, orders, prices = made_up(0.01)
    assert all(m >= 30 * 1440 for m, _, _ in b.events(days, orders[0], prices[0].reshape(-1)))
