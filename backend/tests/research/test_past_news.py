from datetime import date, datetime, timezone

import httpx

from research import past_news as p

FEED = b"""<rss><channel><item><title>Old</title><link>https://x/1</link><pubDate>Sat, 14 Mar 2026 20:00:00 GMT</pubDate></item>
<item><title>Fresh</title><link>https://x/2</link><pubDate>Sun, 15 Mar 2026 22:00:00 GMT</pubDate><description>Text</description></item></channel></rss>"""


def test_only_copies_from_before_the_question_are_used():
    rows = [["20260315001000"], ["20260315234400"], ["20260315234600"], ["20260317120000"], ["20260318234501"]]
    assert p.last_copies(rows, [date(2026, 3, d) for d in (15, 16, 17, 18)]) == {date(2026, 3, 15): "20260315234400", date(2026, 3, 17): "20260317120000"}


def test_only_the_last_24_hours_count():
    stories = p.known_then("A", FEED, datetime(2026, 3, 15, 23, 44, tzinfo=timezone.utc))
    assert [s["title"] for s in stories] == ["Fresh"] and stories[0]["published_at"].startswith("2026-03-15T22:00")


def test_a_story_from_after_the_copy_is_not_moved_back():
    later = FEED.replace(b"15 Mar 2026 22:00", b"17 Mar 2026 08:00")
    assert p.known_then("A", later, datetime(2026, 3, 15, 23, 44, tzinfo=timezone.utc)) == []


def test_a_neighbour_of_the_copy_is_noticed():
    reply = httpx.Response(200, request=httpx.Request("GET", "https://web.archive.org/web/20260401120000id_/https://x/feed"))
    assert p.made(reply, "20260315234400") == datetime(2026, 4, 1, 12, tzinfo=timezone.utc)
