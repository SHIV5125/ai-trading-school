"""Every daily option price of Nifty and Bank Nifty since 2001 (exchange data, collected on Hugging Face; never republish).

Needs pyarrow, which is not in requirements.txt: Windows Smart App Control blocks a part of it, so only its reader is used here. In an environment of its own:
python options_data.py      downloads data/options_india/*.parquet (130 MB) and packs them into NIFTY.npz and BANKNIFTY.npz
"""
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import httpx
import numpy as np

FOLDER = Path(__file__).parents[2] / "data" / "options_india"
SITE, VERSION = "https://huggingface.co/{0}datasets/rissin/nse-options-intraday", "8f7739cab3f38abdcbc6332a6d0a83e1341326e3"
NUMBERS = {"strike": "strike", "open": "open", "high": "high", "low": "low", "close": "close", "volume": "volume", "oi": "oi", "settle": "settle_price"}


def download() -> None:
    FOLDER.mkdir(parents=True, exist_ok=True)
    with httpx.Client(timeout=90, follow_redirects=True, headers={"User-Agent": "python-research-client/1.0"}) as client, ThreadPoolExecutor(8) as pool:
        files = client.get(SITE.format("api/"), params={"blobs": "true"}).raise_for_status().json()["siblings"]

        def one(file: dict) -> None:
            to = FOLDER / file["rfilename"].split("/")[-1]
            if not to.exists() or to.stat().st_size != file["size"]:
                to.write_bytes(client.get(f"{SITE.format('')}/resolve/{VERSION}/{file['rfilename']}").raise_for_status().content)

        list(pool.map(one, [f for f in files if "historical_daily" in f["rfilename"] and "FAKE" not in f["rfilename"]]))


def words(table, name: str) -> tuple[np.ndarray, np.ndarray]:
    """A text column as its different words and, for every row, the number of the word (-1 = empty)."""
    seen, rows = [], []
    for c in table[name].chunks:
        at = c.indices.to_numpy(zero_copy_only=False).astype(float)
        rows.append(np.where(np.isfinite(at), at + len(seen), -1).astype(int))
        seen += [str(x) for x in c.dictionary.to_pylist()]
    return np.array(seen), np.concatenate(rows)


def dates(table, name: str) -> np.ndarray:
    if "string" not in str(table.schema.field(name).type) and "dictionary" not in str(table.schema.field(name).type):
        return np.concatenate([c.to_numpy(zero_copy_only=False) for c in table[name].chunks]).astype("datetime64[D]")
    seen, rows = words(table, name)
    return np.append(np.array([x[:10] for x in seen], "datetime64[D]"), np.datetime64("NaT", "D"))[rows]


def pack(index: str) -> None:
    import pyarrow.parquet as pq

    parts = {k: [] for k in ("day", "expiry", "call", *NUMBERS)}
    for file in sorted(FOLDER.glob(f"{index}_*.parquet")):
        kinds = pq.read_schema(file)
        table = pq.read_table(file, read_dictionary=[n for n in ("date", "expiry", "option_type") if "string" in str(kinds.field(n).type)])
        kind, row = words(table, "option_type")
        parts["day"].append(dates(table, "date"))
        parts["expiry"].append(dates(table, "expiry"))
        parts["call"].append((kind == "CE")[row])
        for k, n in NUMBERS.items():
            parts[k].append(np.concatenate([c.to_numpy(zero_copy_only=False) for c in table[n].chunks]).astype(np.float64 if k in ("volume", "oi") else np.float32))
    d = {k: np.concatenate(v) for k, v in parts.items()}
    known = ~np.isnat(d["expiry"])  # 230 rows of 2012 have no expiry
    d = {k: v[known] for k, v in d.items()}
    order = np.lexsort((d["call"], d["strike"], d["expiry"], d["day"]))
    np.savez(FOLDER / f"{index}.npz", **{k: v[order] for k, v in d.items()})
    print(index, len(order), "rows,", (~known).sum(), "without an expiry left out")


if __name__ == "__main__":
    download()
    for name in sys.argv[1:] or ("NIFTY", "BANKNIFTY"):
        pack(name)
