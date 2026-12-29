import json
from datetime import datetime, timezone

from app.api.practice import read_practice


def test_a_line_cut_off_by_a_power_cut_is_skipped(tmp_path):
    (tmp_path / "now.json").write_text(json.dumps({"updated": datetime.now(timezone.utc).isoformat()}))
    (tmp_path / "finished.jsonl").write_bytes(b'{"seed": 1}\n{"se\n' + b"\0" * 9 + b'\n{"seed": 4}\n')
    seen = read_practice(tmp_path)
    assert [group["seed"] for group in seen["finished"]] == [1, 4] and seen["finished_count"] == 2
