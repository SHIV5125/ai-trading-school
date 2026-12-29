"""Published accounts of all US companies, as they were first filed, from the SEC. Free.

Run from backend: python -m research.sec_files 2014q1 2018q1        downloads one zip file per quarter to data/sec
The SEC asks programs to name a contact. The owner sets it as the environment variable SEC_CONTACT. It is never stored or printed here.
"""
import os
import sys
import time
from pathlib import Path

import httpx

FOLDER = Path(__file__).parents[2] / "data" / "sec"
URL = "https://www.sec.gov/files/dera/data/financial-statement-data-sets/{0}.zip"


def quarters(first: str, last: str) -> list[str]:
    number = lambda q: int(q[:4]) * 4 + int(q[5]) - 1
    return [f"{n // 4}q{n % 4 + 1}" for n in range(number(first), number(last) + 1)]


def main(first: str, last: str) -> None:
    contact = os.environ.get("SEC_CONTACT")
    if not contact:
        raise SystemExit("Set the environment variable SEC_CONTACT first.")
    FOLDER.mkdir(exist_ok=True)
    with httpx.Client(timeout=120, headers={"User-Agent": contact}) as client:  # redirects are not followed, so the contact stays with the SEC
        for quarter in quarters(first, last):
            file = FOLDER / f"{quarter}.zip"
            if file.exists():
                continue
            answer = client.get(URL.format(quarter))
            if answer.status_code != 200 or answer.content[:2] != b"PK":
                raise SystemExit(f"{quarter}: the SEC answered {answer.status_code}")
            file.with_suffix(".part").write_bytes(answer.content)
            file.with_suffix(".part").rename(file)
            print(quarter, f"{len(answer.content) / 1e6:.0f} MB", flush=True)
            time.sleep(1)


if __name__ == "__main__":
    main(*sys.argv[1:3])
