"""How much every US company changed the words of its yearly report (10-K) against the year before. Texts: huggingface.co/datasets/eloukas/edgar-corpus (Apache 2.0).

Push main to a branch research/report_changes_data: GitHub's computers load the texts in minutes, a laptop needs hours. The file report_changes.npz arrives on a results/... branch and belongs in data/.
Run from backend: python -m research.report_changes_data      reads the reports of 2012 to 2017 (11 GB, each file is deleted after counting its words), writes data/reports/YEAR.npz and data/report_changes.npz
"""
import json
import re
import shutil
import time
import zlib
from collections import Counter
from pathlib import Path

import httpx
import numpy as np

FOLDER = Path(__file__).parents[2] / "data" / "reports"
URL = "https://huggingface.co/datasets/eloukas/edgar-corpus/resolve/7e90f0f342569b35213445f809cfaf3b91f9964f/{0}/{1}.jsonl"
YEARS = range(2012, 2018)  # the calendar year in which the reported business year ended, not the year of filing
WORD = re.compile(r"[a-z]{2,}")  # numbers are left out, they change every year
LEAST = 1000  # words; shorter ones only point to another document


def download(url: str, to: Path) -> None:
    """Goes on where a broken connection stopped."""
    for wait in (2, 10, 30, 60, 120, None):
        have = to.stat().st_size if to.exists() else 0
        try:
            with httpx.stream("GET", url, timeout=60, follow_redirects=True, headers={"User-Agent": "python-research-client/1.0", "Range": f"bytes={have}-"}) as r:
                if r.status_code == 416:  # nothing is missing
                    return
                r.raise_for_status()
                with to.open("ab" if r.status_code == 206 else "wb") as f:
                    for part in r.iter_bytes(1 << 20):
                        f.write(part)
            return
        except httpx.HTTPError:
            if wait is None:
                raise
            time.sleep(wait)


def words(report: dict) -> Counter:
    return Counter(WORD.findall(" ".join(v for k, v in report.items() if k.startswith("section") and v).lower()))


def count(year: int) -> None:
    """The words of every report of one year: company number, and for each the numbers of its words and how often they appear."""
    company, start, word, often = [], [0], [], []
    for part in ("train", "validate", "test"):
        raw = FOLDER / f"{year}-{part}.jsonl"
        download(URL.format(year, part), raw)
        with raw.open(encoding="utf-8") as f:
            for line in f:
                report = json.loads(line)
                found = words(report)
                if found.total() < LEAST:
                    continue
                company.append(int(report["cik"]))
                word.append(np.fromiter((zlib.crc32(w.encode()) for w in found), np.uint32, len(found)))
                often.append(np.fromiter(found.values(), np.int32, len(found)))
                start.append(start[-1] + len(found))
        raw.unlink()
    np.savez_compressed(FOLDER / f"{year}.npz", company=np.array(company), start=np.array(start), word=np.concatenate(word), often=np.concatenate(often))
    print(year, len(company), "reports", flush=True)


def likeness(a: tuple, b: tuple) -> tuple[float, float]:
    """Two reports: the cosine of their word counts, and the part of all different words that both use."""
    (wa, na), (wb, nb) = a, b
    both, i, j = np.intersect1d(wa, wb, return_indices=True)
    cosine = float((na[i].astype(float) * nb[j]).sum() / np.sqrt((na.astype(float) ** 2).sum() * (nb.astype(float) ** 2).sum()))
    return cosine, len(both) / (len(wa) + len(wb) - len(both))


def load(year: int) -> dict[int, tuple]:
    with np.load(FOLDER / f"{year}.npz") as z:
        company, start, word, often = (z[k] for k in ("company", "start", "word", "often"))
    out = {}
    for n, c in enumerate(company.tolist()):
        part = slice(start[n], start[n + 1])
        if c not in out or start[n + 1] - start[n] > len(out[c][0]):  # two reports in one year: the longer one
            out[c] = word[part], often[part]
    return out


def main() -> None:
    FOLDER.mkdir(parents=True, exist_ok=True)
    for year in YEARS:
        if not (FOLDER / f"{year}.npz").exists():
            count(year)
    rows, old = [], load(YEARS[0])
    for year in YEARS[1:]:
        new = load(year)
        rows += [(c, year, *likeness(old[c], new[c]), old[c][1].sum(), new[c][1].sum()) for c in new if c in old]
        old = new
    company, when, cosine, shared, before, after = zip(*rows)
    np.savez(FOLDER.with_name("report_changes.npz"), company=company, year=when, cosine=cosine, shared=shared, words_before=before, words=after)
    print(len(rows), "comparisons")
    if (saved := Path("/tmp/results")).is_dir():  # on GitHub
        shutil.copy(FOLDER.with_name("report_changes.npz"), saved)


if __name__ == "__main__":
    main()
