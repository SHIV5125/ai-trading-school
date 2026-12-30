"""The notebook that anybody can start on a free graphics card (notebooks/school.ipynb)."""
import json
from pathlib import Path

from research.ai_school import PAIRS, PRACTICE, ROUNDS, VARIANTS

CELLS = [("".join(c["source"]), c["cell_type"]) for c in json.loads((Path(__file__).parents[3] / "notebooks" / "school.ipynb").read_text(encoding="utf-8"))["cells"]]


def test_it_starts_versions_that_exist_and_its_program_can_be_read():
    code = [source for source, kind in CELLS if kind == "code"]
    settings = {}
    exec(code[0], settings)
    assert settings["HOURS"] > 0 and all(name in VARIANTS for name in settings["TRADERS"].split())
    for source in code:
        compile("\n".join(line for line in source.splitlines() if not line.startswith("!")), "cell", "exec")


def test_the_picture_fits_to_the_school():
    everything = " ".join(source for source, _ in CELLS)
    assert ROUNDS == 144 and "np.arange(1, 145)" in everything and f"of {len(PRACTICE) * len(PAIRS)} accounts" in everything
