"""Headlines of past days exactly as they stood on the news pages, for the school of the AI traders (research/ai_school.py).

The Internet Archive (web.archive.org) kept copies of the same news feeds the live AI reads, about every 15 minutes from March to May 2026, fewer later. For every day the last
copy before 23:45 UTC is taken, when a trader that decides once a day is asked. So nothing that was written later can slip in. One request at a time.
The texts belong to the news pages: data/past_news stays on this PC and is never published. Days that are already here are kept: python -m research.past_news [first day] [last day]
"""
import json
import logging
import re
import sys
import time
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from xml.etree import ElementTree

import httpx

from app.analyst.news import FEEDS, parse_feed

log = logging.getLogger("past_news")
FOLDER = Path(__file__).parents[2] / "data" / "past_news"
INDEX, COPY = "https://web.archive.org/cdx/search/cdx", "https://web.archive.org/web/{}id_/{}"  # id_ means: as it was, without the archive's own additions
ASKED = timedelta(hours=23, minutes=45)
DAY, PAUSE, TRIES = timedelta(days=1), 3, 4


def moment(stamp: str) -> datetime:
    return datetime.strptime(stamp, "%Y%m%d%H%M%S").replace(tzinfo=timezone.utc)


def get(client: httpx.Client, url: str, **options) -> httpx.Response:
    for n in range(TRIES):
        time.sleep(PAUSE * 4**n)  # longer every time it is refused
        try:
            return client.get(url, **options).raise_for_status()
        except httpx.HTTPError as error:
            log.info("again: %s", type(error).__name__)
    raise RuntimeError("the archive does not answer")


def last_copies(rows: list[list[str]], days: list[date]) -> dict[date, str]:
    """For every day the last copy of that day before the trader is asked."""
    stamps, found = sorted(r[0] for r in rows), {}
    for day in days:
        begins = datetime(day.year, day.month, day.day, tzinfo=timezone.utc)
        if fit := [s for s in stamps if begins <= moment(s) <= begins + ASKED]:
            found[day] = fit[-1]
    return found


def known_then(source: str, content: bytes, seen: datetime) -> list[dict]:
    """The stories of the 24 hours before the copy was made."""
    stories = parse_feed(source, content, seen + timedelta(days=9999))  # it moves later times back to this one, so a story from after the copy stays recognisable
    return [{**s, "published_at": s["published_at"].isoformat(), "seen_at": seen.isoformat()} for s in stories if seen - DAY < s["published_at"] <= seen]


def made(reply: httpx.Response, stamp: str) -> datetime:
    """When the copy was really made. The archive may answer with a neighbour of the one that was asked for."""
    found = re.search(r"/web/(\d{14})", str(reply.url))
    return moment(found[1] if found else stamp)


def main(first: date, last: date) -> None:
    FOLDER.mkdir(parents=True, exist_ok=True)
    days = [d for d in (first + timedelta(days=n) for n in range((last - first).days + 1)) if not (FOLDER / f"{d}.json").exists()]
    if not days:
        return print("nothing to do")
    with httpx.Client(timeout=60, follow_redirects=True, headers={"User-Agent": "python-research-client/1.0"}) as client:
        copies = {}
        for source, url in FEEDS.items():
            rows = get(client, INDEX, params={"url": url, "from": f"{days[0]:%Y%m%d}", "to": f"{days[-1]:%Y%m%d}", "output": "json", "fl": "timestamp", "filter": "statuscode:200"}).json()[1:]
            copies[source] = last_copies(rows, days)
            print(source, "has copies of", len(copies[source]), "of", len(days), "days", flush=True)
        failed = 0
        for day in days:
            stories, sources, whole = [], [], True
            midnight = datetime(day.year, day.month, day.day, tzinfo=timezone.utc)
            for source, url in FEEDS.items():
                if stamp := copies[source].get(day):
                    try:
                        reply = get(client, COPY.format(stamp, url))
                        if not midnight <= (seen := made(reply, stamp)) <= midnight + ASKED:
                            raise ValueError(f"the archive gave a copy from {seen}")
                        stories += known_then(source, reply.content, seen)
                        sources.append(source)
                    except RuntimeError as error:
                        whole = False
                        log.warning("%s %s: %s", day, source, error)
                    except (ElementTree.ParseError, ValueError) as error:
                        log.warning("%s %s skipped: %s", day, source, error)
            if not whole:  # never keep half a day: the next start loads it again
                failed += 1
                continue
            (FOLDER / f"{day}.json").write_text(json.dumps({"sources": sources, "stories": stories}, ensure_ascii=False, indent=1), encoding="utf-8")
            print(day, len(stories), "stories from", len(sources), "pages", flush=True)
    if failed:
        raise SystemExit(f"{failed} days are missing, start again")


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)
    main(*(date.fromisoformat(d) for d in (sys.argv[1:3] if len(sys.argv) > 2 else ("2026-03-15", "2026-05-25"))))
