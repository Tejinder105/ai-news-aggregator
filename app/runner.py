import logging

from .config import YOUTUBE_CHANNELS
from .database.repository import Repository
from .scrapers.anthropic import AnthropicScraper
from .scrapers.openai import OpenAIScraper
from .scrapers.youtube import YouTubeScraper

logger = logging.getLogger(__name__)


def run_scrapers(hours: int = 24) -> dict:
    results = {"youtube": [], "openai": [], "anthropic": [], "errors": {}}
    videos = []
    feeds = [
        ("youtube", channel, lambda channel=channel: YouTubeScraper().get_latest_videos(channel, hours=hours))
        for channel in YOUTUBE_CHANNELS
    ]
    feeds.extend([
        ("openai", "openai", lambda: OpenAIScraper().get_articles(hours=hours)),
        ("anthropic", "anthropic", lambda: AnthropicScraper().get_articles(hours=hours)),
    ])
    for source, feed_id, collect in feeds:
        try:
            items = collect()
        except Exception as exc:
            results["errors"][feed_id] = type(exc).__name__
            logger.warning("Collection failed for %s: %s", feed_id, exc)
            continue
        results[source].extend(items)
        if source == "youtube":
            videos.extend({**item.model_dump(), "channel_id": feed_id} for item in items)

    repo = Repository()
    with repo.session:
        repo.bulk_create_youtube_videos(videos)
        repo.bulk_create_openai_articles([item.model_dump() for item in results["openai"]])
        repo.bulk_create_anthropic_articles([item.model_dump() for item in results["anthropic"]])

    return results


if __name__ == "__main__":
    results = run_scrapers(hours=24)
    for source in ("youtube", "openai", "anthropic"):
        print(f"{source}: {len(results[source])}")
    raise SystemExit(int(bool(results["errors"])))
