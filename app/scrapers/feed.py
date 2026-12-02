import feedparser
import requests


def read_feed(url: str):
    response = requests.get(url, timeout=15)
    response.raise_for_status()
    feed = feedparser.parse(response.content, response_headers={"content-location": response.url})
    if feed.bozo and not feed.entries:
        raise ValueError(f"Unable to parse feed at {url}")
    return feed
