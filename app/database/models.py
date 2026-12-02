from datetime import datetime
from sqlalchemy import CheckConstraint, Column, Computed, DateTime, ForeignKey, String, Text
from sqlalchemy.orm import declarative_base

Base = declarative_base()

DIGEST_SOURCE_TABLES = {
    "youtube": ("youtube_videos", "video_id"),
    "openai": ("openai_articles", "guid"),
    "anthropic": ("anthropic_articles", "guid"),
}


def digest_source_column(source: str) -> Column:
    table, key = DIGEST_SOURCE_TABLES[source]
    return Column(
        String,
        Computed(f"CASE WHEN article_type = '{source}' THEN article_id END", persisted=True),
        ForeignKey(f"{table}.{key}", name=f"fk_digests_{source}_source"),
    )


class YouTubeVideo(Base):
    __tablename__ = "youtube_videos"
    
    video_id = Column(String, primary_key=True)
    title = Column(String, nullable=False)
    url = Column(String, nullable=False)
    channel_id = Column(String, nullable=False)
    published_at = Column(DateTime, nullable=False)
    description = Column(Text)
    transcript = Column(Text, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)


class OpenAIArticle(Base):
    __tablename__ = "openai_articles"
    
    guid = Column(String, primary_key=True)
    title = Column(String, nullable=False)
    url = Column(String, nullable=False)
    description = Column(Text)
    published_at = Column(DateTime, nullable=False)
    category = Column(String, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)


class AnthropicArticle(Base):
    __tablename__ = "anthropic_articles"
    
    guid = Column(String, primary_key=True)
    title = Column(String, nullable=False)
    url = Column(String, nullable=False)
    description = Column(Text)
    published_at = Column(DateTime, nullable=False)
    category = Column(String, nullable=True)
    markdown = Column(Text, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)


class Digest(Base):
    __tablename__ = "digests"
    __table_args__ = (
        CheckConstraint(
            "article_type IN ('youtube', 'openai', 'anthropic')",
            name="ck_digests_article_type",
        ),
    )
    
    id = Column(String, primary_key=True)
    article_type = Column(String, nullable=False)
    article_id = Column(String, nullable=False)
    youtube_video_id = digest_source_column("youtube")
    openai_article_id = digest_source_column("openai")
    anthropic_article_id = digest_source_column("anthropic")
    url = Column(String, nullable=False)
    title = Column(String, nullable=False)
    summary = Column(Text, nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow)

