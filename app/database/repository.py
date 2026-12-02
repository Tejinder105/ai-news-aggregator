from datetime import datetime, timedelta, timezone
from typing import List, Optional, Dict, Any
from sqlalchemy import func, inspect
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from .models import YouTubeVideo, OpenAIArticle, AnthropicArticle, Digest, SharedDigest
from .connection import get_session


def publication_window(hours: int, as_of: datetime | None) -> tuple[datetime, datetime]:
    end = as_of if as_of is not None else datetime.now(timezone.utc)
    if end.tzinfo is not None:
        end = end.astimezone(timezone.utc).replace(tzinfo=None)
    return end - timedelta(hours=hours), end


class Repository:
    def __init__(self, session: Optional[Session] = None):
        self.session = session or get_session()
    
    def create_youtube_video(self, video_id: str, title: str, url: str, channel_id: str, 
                            published_at: datetime, description: str = "", transcript: Optional[str] = None) -> Optional[YouTubeVideo]:
        existing = self.session.query(YouTubeVideo).filter_by(video_id=video_id).first()
        if existing:
            return None
        video = YouTubeVideo(
            video_id=video_id,
            title=title,
            url=url,
            channel_id=channel_id,
            published_at=published_at,
            description=description,
            transcript=transcript
        )
        self.session.add(video)
        self.session.commit()
        return video
    
    def create_openai_article(self, guid: str, title: str, url: str, published_at: datetime,
                              description: str = "", category: Optional[str] = None) -> Optional[OpenAIArticle]:
        existing = self.session.query(OpenAIArticle).filter_by(guid=guid).first()
        if existing:
            return None
        article = OpenAIArticle(
            guid=guid,
            title=title,
            url=url,
            published_at=published_at,
            description=description,
            category=category
        )
        self.session.add(article)
        self.session.commit()
        return article
    
    def create_anthropic_article(self, guid: str, title: str, url: str, published_at: datetime,
                                description: str = "", category: Optional[str] = None) -> Optional[AnthropicArticle]:
        existing = self.session.query(AnthropicArticle).filter_by(guid=guid).first()
        if existing:
            return None
        article = AnthropicArticle(
            guid=guid,
            title=title,
            url=url,
            published_at=published_at,
            description=description,
            category=category
        )
        self.session.add(article)
        self.session.commit()
        return article
    
    def bulk_create_youtube_videos(self, videos: List[dict]) -> int:
        new_videos = []
        for v in {video["video_id"]: video for video in videos}.values():
            existing = self.session.query(YouTubeVideo).filter_by(video_id=v["video_id"]).first()
            if not existing:
                new_videos.append(YouTubeVideo(
                    video_id=v["video_id"],
                    title=v["title"],
                    url=v["url"],
                    channel_id=v.get("channel_id", ""),
                    published_at=v["published_at"],
                    description=v.get("description", ""),
                    transcript=v.get("transcript")
                ))
        if new_videos:
            self.session.add_all(new_videos)
            self.session.commit()
        return len(new_videos)
    
    def bulk_create_openai_articles(self, articles: List[dict]) -> int:
        return self._bulk_create_articles(OpenAIArticle, articles)
    
    def bulk_create_anthropic_articles(self, articles: List[dict]) -> int:
        return self._bulk_create_articles(AnthropicArticle, articles)

    def _bulk_create_articles(self, model: type[OpenAIArticle] | type[AnthropicArticle], articles: List[dict]) -> int:
        new_articles = []
        for a in {article["guid"]: article for article in articles}.values():
            existing = self.session.query(model).filter_by(guid=a["guid"]).first()
            if not existing:
                new_articles.append(model(
                    guid=a["guid"],
                    title=a["title"],
                    url=a["url"],
                    published_at=a["published_at"],
                    description=a.get("description", ""),
                    category=a.get("category")
                ))
        if new_articles:
            self.session.add_all(new_articles)
            self.session.commit()
        return len(new_articles)
    
    def get_anthropic_articles_without_markdown(self, limit: Optional[int] = None) -> List[AnthropicArticle]:
        query = self.session.query(AnthropicArticle).filter(AnthropicArticle.markdown.is_(None))
        if limit:
            query = query.limit(limit)
        return query.all()
    
    def update_anthropic_article_markdown(self, guid: str, markdown: str) -> bool:
        article = self.session.query(AnthropicArticle).filter_by(guid=guid).first()
        if article:
            article.markdown = markdown
            self.session.commit()
            return True
        return False
    
    def get_youtube_videos_without_transcript(self, limit: Optional[int] = None) -> List[YouTubeVideo]:
        query = self.session.query(YouTubeVideo).filter(YouTubeVideo.transcript.is_(None))
        if limit:
            query = query.limit(limit)
        return query.all()
    
    def update_youtube_video_transcript(self, video_id: str, transcript: str) -> bool:
        video = self.session.query(YouTubeVideo).filter_by(video_id=video_id).first()
        if video:
            video.transcript = transcript
            self.session.commit()
            return True
        return False
    
    def get_articles_without_digest(
        self, limit: Optional[int] = None, *, hours: int | None = None, as_of: datetime | None = None
    ) -> List[Dict[str, Any]]:
        return self._get_articles_without_digest(Digest, limit, hours, as_of)

    def get_articles_without_shared_digest(
        self, limit: Optional[int] = None, *, hours: int | None = None, as_of: datetime | None = None
    ) -> List[Dict[str, Any]]:
        return self._get_articles_without_digest(SharedDigest, limit, hours, as_of)

    def _get_articles_without_digest(self, digest_model, limit, hours, as_of):
        articles = []
        window = publication_window(hours, as_of) if hours is not None else None
        sources = (
            ("youtube", YouTubeVideo, YouTubeVideo.video_id, digest_model.youtube_video_id),
            ("openai", OpenAIArticle, OpenAIArticle.guid, digest_model.openai_article_id),
            ("anthropic", AnthropicArticle, AnthropicArticle.guid, digest_model.anthropic_article_id),
        )
        for source, model, primary_key, foreign_key in sources:
            query = self.session.query(model).filter(
                ~self.session.query(digest_model.id).filter(foreign_key == primary_key).exists()
            )
            if window is not None:
                query = query.filter(model.published_at.between(*window))
            query = query.order_by(model.published_at.desc(), primary_key)
            if limit is not None:
                remaining = limit - len(articles)
                if remaining <= 0:
                    break
                query = query.limit(remaining)
            for article in query:
                articles.append({
                    "type": source,
                    "id": getattr(article, primary_key.key),
                    "row": {column.key: getattr(article, column.key) for column in inspect(model).column_attrs},
                })
        return articles
    
    def create_digest(self, article_type: str, article_id: str, url: str, title: str, summary: str, published_at: Optional[datetime] = None) -> Optional[Digest]:
        return self._create_digest(Digest, article_type, article_id, url, title, summary, published_at)

    def create_shared_digest(
        self, article_type: str, article_id: str, url: str, title: str, summary: str,
        published_at: datetime | None = None,
    ) -> SharedDigest | None:
        return self._create_digest(SharedDigest, article_type, article_id, url, title, summary, published_at)

    def _create_digest(self, digest_model, article_type, article_id, url, title, summary, published_at):
        digest_id = f"{article_type}:{article_id}"
        existing = self.session.get(digest_model, digest_id)
        if existing:
            return None
        
        if published_at:
            if published_at.tzinfo is None:
                published_at = published_at.replace(tzinfo=timezone.utc)
            created_at = published_at
        else:
            created_at = datetime.now(timezone.utc)
        
        digest = digest_model(
            id=digest_id,
            article_type=article_type,
            article_id=article_id,
            url=url,
            title=title,
            summary=summary,
            created_at=created_at
        )
        self.session.add(digest)
        try:
            self.session.commit()
        except IntegrityError:
            self.session.rollback()
            if self.session.get(digest_model, digest_id) is not None:
                return None
            raise
        return digest
    
    def get_recent_digests(self, hours: int = 24, *, as_of: datetime | None = None) -> List[Dict[str, Any]]:
        return self._get_recent_digests(Digest, hours, as_of)

    def get_recent_shared_digests(self, hours: int = 24, *, as_of: datetime | None = None) -> List[Dict[str, Any]]:
        return self._get_recent_digests(SharedDigest, hours, as_of)

    def _get_recent_digests(self, digest_model, hours, as_of):
        published_at = func.coalesce(
            YouTubeVideo.published_at, OpenAIArticle.published_at, AnthropicArticle.published_at
        )
        digests = (
            self.session.query(digest_model)
            .outerjoin(YouTubeVideo, digest_model.youtube_video_id == YouTubeVideo.video_id)
            .outerjoin(OpenAIArticle, digest_model.openai_article_id == OpenAIArticle.guid)
            .outerjoin(AnthropicArticle, digest_model.anthropic_article_id == AnthropicArticle.guid)
            .filter(published_at.between(*publication_window(hours, as_of)))
            .order_by(published_at.desc(), digest_model.id)
            .all()
        )
        
        return [
            {
                "id": d.id,
                "article_type": d.article_type,
                "article_id": d.article_id,
                "url": d.url,
                "title": d.title,
                "summary": d.summary,
                "created_at": d.created_at
            }
            for d in digests
        ]

