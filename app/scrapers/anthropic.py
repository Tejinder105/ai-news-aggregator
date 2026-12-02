from datetime import datetime, timedelta, timezone
from typing import List, Optional
from functools import cached_property
from pydantic import BaseModel
from .feed import article_fields, read_feed, recent_article_entries


class AnthropicArticle(BaseModel):
    title: str
    description: str
    url: str
    guid: str
    published_at: datetime
    category: Optional[str] = None


class AnthropicScraper:
    def __init__(self):
        self.rss_urls = [
            "https://raw.githubusercontent.com/Olshansk/rss-feeds/main/feeds/feed_anthropic_news.xml",
            "https://raw.githubusercontent.com/Olshansk/rss-feeds/main/feeds/feed_anthropic_research.xml",
            "https://raw.githubusercontent.com/Olshansk/rss-feeds/main/feeds/feed_anthropic_engineering.xml",
        ]
    @cached_property
    def converter(self):
        from docling.document_converter import DocumentConverter

        return DocumentConverter()

    def get_articles(self, hours: int = 24) -> List[AnthropicArticle]:
        now = datetime.now(timezone.utc)
        cutoff_time = now - timedelta(hours=hours)
        articles = []
        seen_guids = set()
        
        for rss_url in self.rss_urls:
            feed = read_feed(rss_url)
            if not feed.entries:
                continue
            
            for entry, published_at in recent_article_entries(feed.entries, cutoff_time):
                guid = entry.get("id", entry.get("link", ""))
                if guid not in seen_guids:
                    seen_guids.add(guid)
                    articles.append(AnthropicArticle(**article_fields(entry, published_at, guid)))
        
        return articles

    def url_to_markdown(self, url: str) -> Optional[str]:
        try:
            result = self.converter.convert(url)
            return result.document.export_to_markdown()
        except Exception:
            return None

if __name__ == "__main__":
    scraper = AnthropicScraper()
    articles: List[AnthropicArticle] = scraper.get_articles(hours=100)
    markdown: str = scraper.url_to_markdown(articles[1].url)
    print(markdown)
