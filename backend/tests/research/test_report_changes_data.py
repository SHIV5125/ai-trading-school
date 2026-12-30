from collections import Counter

import numpy as np
import pytest

from research import report_changes_data as r


def test_words_without_numbers_and_only_from_the_sections():
    assert r.words({"filename": "abc", "section_1": "The Risk, the risk 2015!", "section_7": None, "section_8": "Risk"}) == Counter({"the": 2, "risk": 3})


def test_likeness():
    a, b = (np.array([5, 9], np.uint32), np.array([3, 4])), (np.array([7, 9], np.uint32), np.array([3, 4]))
    assert r.likeness(a, a) == pytest.approx((1, 1))
    assert r.likeness(a, b) == pytest.approx((16 / 25, 1 / 3))
