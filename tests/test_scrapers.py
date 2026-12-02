from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch

from feedparser import FeedParserDict

from app.scrapers.anthropic import AnthropicScraper
from app.scrapers.openai import OpenAIScraper


class ArticleScraperTest(TestCase):
    now = datetime(2026, 1, 10, tzinfo=timezone.utc)

    def entry(self, age=0, **fields):
        return FeedParserDict(published_parsed=(self.now - timedelta(hours=age)).utctimetuple(), **fields)

    def test_openai_preserves_order_duplicates_defaults_and_inclusive_cutoff(self):
        url = "https://example.com/story"
        entries = [
            self.entry(24, link=url, tags=[{"term": "Research"}, {"term": "News"}]),
            self.entry(id=url, title="Duplicate"),
            self.entry(25, title="Too old"),
            FeedParserDict(title="No date"),
        ]
        with patch("app.scrapers.openai.datetime", wraps=datetime) as clock, patch(
            "app.scrapers.openai.read_feed", return_value=SimpleNamespace(entries=entries)
        ):
            clock.now.return_value = self.now
            articles = OpenAIScraper().get_articles()

        self.assertEqual([article.guid for article in articles], [url, url])
        self.assertEqual(articles[0].model_dump(), {
            "title": "", "description": "", "url": url, "guid": url,
            "published_at": self.now - timedelta(hours=24), "category": "Research",
        })
        self.assertEqual(articles[1].title, "Duplicate")
        self.assertIsNone(articles[1].category)

    def test_anthropic_keeps_first_recent_guid_in_feed_order(self):
        feeds = [
            SimpleNamespace(entries=[self.entry(25, id="old"), self.entry(id="a", title="First")]),
            SimpleNamespace(entries=[self.entry(id="a", title="Later"), self.entry(id="old", title="Recent")]),
            SimpleNamespace(entries=[]),
        ]
        with patch("app.scrapers.anthropic.datetime", wraps=datetime) as clock, patch(
            "app.scrapers.anthropic.read_feed", side_effect=feeds
        ):
            clock.now.return_value = self.now
            articles = AnthropicScraper().get_articles()

        self.assertEqual([(article.guid, article.title) for article in articles], [("a", "First"), ("old", "Recent")])

    def test_feed_errors_propagate_to_the_runner(self):
        for module, scraper in (("openai", OpenAIScraper), ("anthropic", AnthropicScraper)):
            with self.subTest(module=module), patch(
                f"app.scrapers.{module}.read_feed", side_effect=OSError("Feed unavailable")
            ):
                with self.assertRaisesRegex(OSError, "Feed unavailable"):
                    scraper().get_articles()
