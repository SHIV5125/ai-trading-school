import json

import numpy as np
import pytest

from research import pick_trading
from research.pick_trading import COST, best, grow, holding, worst_drop

FEE = (1 - COST) / (1 + COST)


def test_money_grows_day_after_day_and_pays_costs_each_time():
    assert grow(np.array([0.1, -0.5]), 1) == pytest.approx([1.1 * FEE, 1.1 * 0.5 * FEE**2])


def test_seven_parts_trade_once_a_week_each():
    gains = np.zeros(15)
    gains[0], gains[7] = 0.7, 1.0  # both hit the first part, the 15th day is not a full week
    assert grow(gains, 7) == pytest.approx([(1.7 + 6) / 7 * FEE, (3.4 + 6) / 7 * FEE**2])


def test_holding_pays_once_and_the_worst_drop_counts_from_the_start():
    assert holding(np.array([0.1, 0.1]), 1) == pytest.approx(1.21 * FEE - 1)
    assert worst_drop(np.array([0.8, 1.2, 0.6])) == pytest.approx(0.5)


def test_only_the_most_liked_coins_are_bought():
    changes = np.arange(40.0).reshape(1, 2, 20)
    assert best(changes, changes)[0] == pytest.approx((17 + 37) / 2)


@pytest.fixture
def folder(tmp_path):
    rng, names = np.random.default_rng(2), ["BTC", *(f"C{k}" for k in range(159))]
    dates, groups = [f"2026-04-{d:02}" for d in range(1, 29)], [names[k : k + 20] for k in range(0, 160, 20)]
    answers = {d: dict(zip(names, rng.normal(0, 0.05, 160).tolist())) for d in dates}
    write = lambda name, rows: (tmp_path / f"{name}.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows))
    write("questions", [{"date": d, "groups": groups, "facts": dict.fromkeys(names, {})} for d in dates])
    write("answers", [{"date": d, "changes": answers[d]} for d in dates])
    for name in ("knows", "guesses"):
        (tmp_path / "picks" / name).mkdir(parents=True)
        for d in dates:
            order = [sorted(g, key=answers[d].get) if name == "knows" else list(rng.permutation(g)) for g in groups]
            picks = {str(c): float(k >= 15) - float(k < 5) for g in order for k, c in enumerate(g)}
            (tmp_path / "picks" / name / f"{d}.json").write_text(json.dumps({"picks": picks}))
    return tmp_path


def test_an_ai_that_did_not_pass_is_refused(folder):
    with pytest.raises(SystemExit, match="not passed"):
        pick_trading.main(folder, "knows", "day")
    (folder / "result.json").write_text(json.dumps({"knows": {"passed": False, "week": {"passed": True}}}))
    with pytest.raises(SystemExit, match="not passed"):
        pick_trading.main(folder, "knows", "day")


def test_knowing_earns_money_and_guessing_does_not(folder, capsys):
    (folder / "result.json").write_text(json.dumps({"knows": {"passed": True}, "guesses": {"passed": True}}))
    pick_trading.main(folder, "knows", "day")
    assert "RESULT: PASS" in capsys.readouterr().out
    pick_trading.main(folder, "guesses", "day")
    assert "RESULT: FAIL" in capsys.readouterr().out
