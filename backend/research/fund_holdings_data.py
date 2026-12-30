"""Downloads what the big funds own (SEC form 13F, once a quarter) and the lists that translate share numbers (CUSIP) into short names.

Free and official. One file at a time, as the SEC asks. Files that are already here are kept: python -m research.fund_holdings_data
"""
import re
import time
import zipfile
from pathlib import Path

import httpx

FOLDER = Path(__file__).parents[2] / "data" / "fund_holdings"
PAGES = {"holdings": "https://www.sec.gov/data-research/sec-markets-data/form-13f-data-sets",
         "names": "https://www.sec.gov/data-research/sec-markets-data/fails-deliver-data"}


def wanted(kind: str, link: str) -> bool:
    """Third quarter of 2013 to the end of 2017. Later files belong to the sealed exam and are not loaded."""
    if kind == "holdings":
        found = re.search(r"/(\d{4})q(\d)_form13f\.zip$", link)
        return bool(found) and (2013, 3) <= (int(found[1]), int(found[2])) <= (2017, 4)
    found = re.search(r"cnsfails(\d{6})[ab]\.zip$", link)
    return bool(found) and "201307" <= found[1] <= "201712"


def main() -> None:
    with httpx.Client(timeout=300, headers={"User-Agent": "python-research-client/1.0"}, follow_redirects=True) as client:
        for kind, page in PAGES.items():
            folder = FOLDER / kind
            folder.mkdir(parents=True, exist_ok=True)
            links = sorted({x for x in re.findall(r'href="([^"]+\.zip)"', client.get(page).raise_for_status().text) if wanted(kind, x)})
            for link in links:
                file = folder / link.rsplit("/", 1)[1]
                if file.exists():
                    continue
                time.sleep(0.5)
                part = file.with_suffix(".part")
                part.write_bytes(client.get("https://www.sec.gov" + link if link.startswith("/") else link).raise_for_status().content)
                with zipfile.ZipFile(part) as z:
                    assert z.testzip() is None, file.name
                part.replace(file)  # only complete files get their name
            files = list(folder.glob("*.zip"))
            print(kind, len(files), "of", len(links), "files,", round(sum(f.stat().st_size for f in files) / 1e6), "MB", flush=True)


if __name__ == "__main__":
    main()
