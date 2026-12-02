from datetime import datetime, timezone

import feedparser
import requests


def read_feed(url: str):
    response = requests.get(url, timeout=15)
    response.raise_for_status()
    feed = feedparser.parse(response.content, response_headers={"content-location": response.url})
    if feed.bozo and not feed.entries:
        raise ValueError(f"Unable to parse feed at {url}")
    return feed


def recent_article_entries(entries, cutoff: datetime):
    for entry in entries:
        published = getattr(entry, "published_parsed", None)
        if not published:
            continue
        published_at = datetime(*published[:6], tzinfo=timezone.utc)
        if published_at >= cutoff:
            yield entry, published_at


def article_fields(entry, published_at: datetime, guid: str) -> dict:
    tags = entry.get("tags")
    return {
        "title": entry.get("title", ""),
        "description": entry.get("description", ""),
        "url": entry.get("link", ""),
        "guid": guid,
        "published_at": published_at,
        "category": tags[0].get("term") if tags else None,
    }
