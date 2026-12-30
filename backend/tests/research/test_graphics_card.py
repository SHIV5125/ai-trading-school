from research.graphics_card import work


def test_whole_comparisons_first_and_nothing_twice():
    jobs = work(["a", "b"], lambda account: account == "b-0-0")
    assert jobs[:4] == [("a", 0, 0), ("a", 1, 0), ("b", 1, 0), ("a", 2, 0)] and len(jobs) == 2 * 6 * 4 - 1
