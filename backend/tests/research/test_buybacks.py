import numpy as np
import pytest

from research import buybacks as b
from research.shares_factory import Shares

PAGE = r'''<h1>X Ltd.</h1><p>Buyback Price &#8377;1,500 per share</p><p>Record Date February 23, 2022</p><table><tr><td>Reserved Category for Small Shareholders</td><td>2 Equity Shares out of every 9 Fully paid-up Equity
Shares held on the Record Date.</td></tr><tr><td>General Category for all other Eligible Shareholders</td><td>1 Equity Shares out of every 111</td></tr></table>
Acceptance Ratio (Retail) May 18, 2017 2.85% Rs 2,850.00 Rs 16,000.00 Cr NA Mar 09, 2022 1.08% Rs 4,500.00 Rs 18,000.00 Cr 24.00% X Buyback Detail
Finalisation of Buyback Acceptance Thu, Mar 31, 2022 Last Date for settlment of bids Fri, Apr 1, 2022
<script>x = "{\"company_name\":\"X Ltd.\",\"type_of_buyback\":\"tender-offer-buyback\",\"nse_symbol\":\"XX\"}"</script>'''


def test_the_reader_finds_every_field():
    o = b.read(PAGE)
    assert (o.company, o.symbol, o.tender, o.price) == ("X Ltd.", "XX", True, 1500)
    assert (o.record, o.settled) == (np.datetime64("2022-02-23"), np.datetime64("2022-04-01"))
    assert o.sure == pytest.approx(2 / 9) and o.published == pytest.approx(0.24)
    unknown = b.read(PAGE.replace("Reserved Category", "").replace("24.00%", "NA").replace("Record Date February", "Date February"))
    assert np.isnan(unknown.sure) and np.isnan(unknown.published) and np.isnat(unknown.record)


def table(close):
    close = np.array([close, [50.0] * len(close)])
    days = np.arange("2022-01-03", "2022-12-31", dtype="datetime64[D]")
    days = days[np.is_busday(days)][: close.shape[1]]
    return Shares(np.array(["XX", "YY"]), days, close, close, close, close, close, np.full(close.shape, 1e9))


def case(s, sure=0.5, published=np.nan, price=120.0, bought=2, sold=20):
    return b.Case(b.Offer("X", "XX", True, s.days[bought + 3], s.days[sold - 2], price, sure, published), bought, sold, 0)


def test_one_offer_by_hand():
    s = table([100.0] * 10 + [90.0] * 20)
    mine, same = b.earned(s, case(s), b.market(s))
    spent, given, back = 1800 * 100, 900 * 120, 900 * 90
    assert mine == pytest.approx(given + back - spent - 0.0025 * (spent + given + back) - 50)
    assert same == pytest.approx(180_000 * (b.market(s)[20] / b.market(s)[2] - 1))
    assert b.earned(s, case(s, published=0.8), b.market(s))[0] > mine > b.earned(s, case(s, sure=np.nan, published=0.8), b.market(s), "careful")[0]


def test_too_valuable_on_the_record_date_means_nothing_is_accepted():
    s = table([100.0] * 5 + [112.0] * 25)
    assert b.earned(s, case(s, sure=1.0, price=200.0), b.market(s))[0] == pytest.approx(180_000 * 0.12 - 0.0025 * 180_000 * 2.12 - 50)


def test_the_days_are_counted_from_the_record_and_the_settlement_day():
    s = table([100.0] * 60)
    offer = b.Offer("X", "XX", True, s.days[10], s.days[25], 120.0, 0.5, np.nan)
    found, lost = b.cases(s, [offer, offer._replace(symbol="NOT"), offer._replace(record=s.days[50]), offer._replace(settled=np.datetime64("NaT"))], "2022-01-01")
    assert [(c.bought, c.sold) for c in found] == [(7, 27), (7, 40)]
    assert lost == {"no price table": 1, "not finished before the end": 1, "price unknown": 0, "no trading on the day to buy": 0}
    still = s._replace(rupees=s.rupees.copy())
    still.rupees[0, 27:30] = 0  # nobody buys for three days
    assert [(c.bought, c.sold) for c in b.cases(still, [offer], "2022-01-01")[0]] == [(7, 30)]
    still.rupees[0, 7] = 0
    assert b.cases(still, [offer], "2022-01-01")[1]["no trading on the day to buy"] == 1


def test_official_papers_come_first_and_pages_fill_the_holes():
    row = {"company": "X Limited", "nse_symbol": "", "record_date": "2022-02-24", "settled": "", "closed": "", "price": "1500", "sure": "", "acceptance_small": "0.4"}
    page = b.read(PAGE)
    both = b.join([page, page._replace(company="Other", symbol="OO")], b.official([row, row | {"company": "Early Ltd", "record_date": "2018-01-05"}]))
    assert [(o.company, o.symbol, o.published) for o in both] == [("X Limited", "XX", 0.4), ("Early Ltd", "", 0.4), ("Other", "OO", pytest.approx(0.24))]
    assert both[0].settled == page.settled and both[0].sure == page.sure and both[0].record == np.datetime64("2022-02-24")
