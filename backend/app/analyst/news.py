"""Collects headlines from free public news feeds. No account or key needed."""
import asyncio
import html
import logging
import re
import xml.etree.ElementTree as ElementTree
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime

import httpx
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert

from app.database.connection import Session
from app.database.tables import NewsStory

log = logging.getLogger("news")
FEEDS = {
    "CoinDesk": "https://www.coindesk.com/arc/outboundfeeds/rss/",
    "Cointelegraph": "https://cointelegraph.com/rss",
    "Decrypt": "https://decrypt.co/feed",
    "Bitcoin Magazine": "https://bitcoinmagazine.com/feed",
    "The Block": "https://www.theblock.co/rss.xml",
    "CryptoSlate": "https://cryptoslate.com/feed/",
    "US Federal Reserve": "https://www.federalreserve.gov/feeds/press_all.xml",
}
LARGEST_FEED = 5_000_000  # bytes
SUMMARY_LENGTH = 200


def plain(text: str | None, length: int) -> str:
    """Feed text without HTML, on one line."""
    text = html.unescape(re.sub(r"<[^>]*>", " ", html.unescape(text or "")))
    text = " ".join(text.split())
    return text if len(text) <= length else text[: length - 1].rstrip() + "…"


def parse_feed(source: str, content: bytes, now: datetime) -> list[dict]:
    stories = {}
    for item in ElementTree.fromstring(content).iter("item"):
        title, link = plain(item.findtext("title"), 300), (item.findtext("link") or "").strip()
        if not title or not link.startswith(("https://", "http://")):
            continue
        try:
            published = parsedate_to_datetime(item.findtext("pubDate") or "")
            published = published if published.tzinfo else published.replace(tzinfo=timezone.utc)
        except ValueError:
            published = now
        stories[link] = {"link": link, "source": source, "title": title, "published_at": min(published, now),
                         "summary": plain(item.findtext("description"), SUMMARY_LENGTH)}
    return list(stories.values())


def save_stories(stories: list[dict]) -> int:
    """Stories already stored are left as they were first seen."""
    if not stories:
        return 0
    with Session.begin() as db:
        return len(db.scalars(insert(NewsStory).on_conflict_do_nothing(index_elements=["link"]).returning(NewsStory.id), stories).all())


async def collect_news() -> int:
    """Read every feed once. A feed that fails is skipped until next time. Returns the number of new stories."""
    async with httpx.AsyncClient(timeout=20, follow_redirects=True) as client:
        replies = await asyncio.gather(*(client.get(url) for url in FEEDS.values()), return_exceptions=True)
    new = 0
    for source, reply in zip(FEEDS, replies):
        try:
            if isinstance(reply, BaseException):
                raise reply
            reply.raise_for_status()
            if len(reply.content) > LARGEST_FEED:
                raise ValueError("feed is too large")
            new += save_stories(parse_feed(source, reply.content, datetime.now(timezone.utc)))
        except (httpx.HTTPError, ElementTree.ParseError, ValueError) as error:
            log.warning("%s skipped: %s", source, error or type(error).__name__)
    return new


def recent_stories(now: datetime, hours: int = 24, limit: int = 25) -> list[NewsStory]:
    """The newest stories, newest first."""
    with Session() as db:
        return list(db.scalars(select(NewsStory).where(NewsStory.published_at > now - timedelta(hours=hours), NewsStory.published_at <= now)
                               .order_by(NewsStory.published_at.desc(), NewsStory.id).limit(limit)))
