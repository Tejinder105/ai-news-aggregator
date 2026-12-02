from datetime import datetime, timedelta, timezone
from typing import List, Optional
from pydantic import BaseModel
from .feed import article_fields, read_feed, recent_article_entries


class OpenAIArticle(BaseModel):
    title: str
    description: str
    url: str
    guid: str
    published_at: datetime
    category: Optional[str] = None
    

class OpenAIScraper:
    def __init__(self):
        self.rss_url = "https://openai.com/news/rss.xml"

    def get_articles(self, hours: int = 24) -> List[OpenAIArticle]:
        feed = read_feed(self.rss_url)
        if not feed.entries:
            return []
        
        now = datetime.now(timezone.utc)
        cutoff_time = now - timedelta(hours=hours)
        return [
            OpenAIArticle(**article_fields(entry, published_at, entry.get("id", entry.get("link", ""))))
            for entry, published_at in recent_article_entries(feed.entries, cutoff_time)
        ]

  
if __name__ == "__main__":
    scraper = OpenAIScraper()
    articles: List[OpenAIArticle] = scraper.get_articles(hours=50)
