"""The picture of the brain shows exactly what the trading code computes."""
import httpx
import numpy as np
import pytest

from app.api import brain
from app.traders.brain import BUY_ABOVE, STYLES, WEIGHTS, decide

RANDOM = np.random.default_rng(3)
COUNCIL = {"name": "2027-01-01", "generations": 30, "members": [{"style": s, "weights": RANDOM.normal(0, 0.7, WEIGHTS).tolist()} for s in STYLES]}


def test_the_neurons_in_the_picture_add_up_to_the_real_vote():
    for _ in range(20):
        market = RANDOM.normal(0, 1, 10)
        seen = [brain.thoughts(m, market) for m in COUNCIL["members"]]
        for member, s in zip(COUNCIL["members"], seen):
            output = sum(s["neurons"]) + member["weights"][-1]
            assert np.isclose(output / (1 + abs(output)), s["vote"], atol=1e-3)
            hidden = ~STYLES[member["style"]].mask
            assert not np.array(s["wires"])[:, hidden].any()
        weights, masks = np.array([m["weights"] for m in COUNCIL["members"]]), np.array([STYLES[m["style"]].mask for m in COUNCIL["members"]])
        vote = np.mean([s["vote"] for s in seen])
        if abs(vote - BUY_ABOVE) > 1e-3:
            assert (decide(weights, masks, market, 0.0, 0.0, 1.0, 0.0) > 0) == (vote > BUY_ABOVE)


def test_the_newest_council_is_used_and_kept_when_github_fails(monkeypatch):
    state = {"ok": True}

    def answer(request):
        if not state["ok"]:
            return httpx.Response(500)
        if "contents" in str(request.url):
            return httpx.Response(200, json=[{"name": n} for n in ("2026-12-26.json", "2027-01-01.json", "zzz.json")])
        assert str(request.url).endswith("/councils/2027-01-01.json")
        return httpx.Response(200, json=COUNCIL)

    real = httpx.Client
    monkeypatch.setattr(brain.httpx, "Client", lambda **o: real(transport=httpx.MockTransport(answer)))
    monkeypatch.setattr(brain, "_saved", {"next": 0.0, "value": None})
    first = brain.newest_council()
    assert first["name"] == "2027-01-01"
    state["ok"], brain._saved["next"] = False, 0.0
    assert brain.newest_council() == first


@pytest.mark.parametrize("change", [{"style": "unknown"}, {"weights": [1.0]}, {"weights": [float("nan")] * WEIGHTS}])
def test_a_strange_council_is_refused(change):
    with pytest.raises(ValueError):
        brain.clean({**COUNCIL, "members": [{**COUNCIL["members"][0], **change}]})
