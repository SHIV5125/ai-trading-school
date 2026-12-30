from research.fund_holdings_data import wanted


def test_only_the_years_before_the_sealed_exam_are_loaded():
    base = "/files/structureddata/data/form-13f-data-sets/"
    assert [wanted("holdings", base + n) for n in ("2013q2_form13f.zip", "2013q3_form13f.zip", "2017q4_form13f.zip", "2018q1_form13f.zip", "01dec2024-28feb2025_form13f.zip")] == [False, True, True, False, False]
    assert [wanted("names", "/x/cnsfails" + n) for n in ("201306b.zip", "201307a.zip", "201712b.zip", "202410a.zip")] == [False, True, True, False]
