from datetime import datetime
from sqlalchemy import (
    CheckConstraint, Column, Computed, Date, DateTime, ForeignKey, Identity,
    Index, Integer, JSON, String, Text, UniqueConstraint, func,
)
from sqlalchemy.dialects.postgresql import JSONB
from app.subscriptions import DEFAULT_STORY_COUNT, STORY_COUNTS, TOPICS
from sqlalchemy.orm import declarative_base

Base = declarative_base()

DIGEST_SOURCE_TABLES = {
    "youtube": ("youtube_videos", "video_id"),
    "openai": ("openai_articles", "guid"),
    "anthropic": ("anthropic_articles", "guid"),
}


def digest_source_column(source: str, constraint_prefix: str = "digests") -> Column:
    table, key = DIGEST_SOURCE_TABLES[source]
    return Column(
        String,
        Computed(f"CASE WHEN article_type = '{source}' THEN article_id END", persisted=True),
        ForeignKey(f"{table}.{key}", name=f"fk_{constraint_prefix}_{source}_source"),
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


class SharedDigest(Base):
    __tablename__ = "shared_digests"
    __table_args__ = (
        CheckConstraint(
            "article_type IN ('youtube', 'openai', 'anthropic')",
            name="ck_shared_digests_article_type",
        ),
        CheckConstraint("id = article_type || ':' || article_id", name="ck_shared_digests_id"),
    )

    id = Column(String, primary_key=True)
    article_type = Column(String, nullable=False)
    article_id = Column(String, nullable=False)
    youtube_video_id = digest_source_column("youtube", "shared_digests")
    openai_article_id = digest_source_column("openai", "shared_digests")
    anthropic_article_id = digest_source_column("anthropic", "shared_digests")
    url = Column(String, nullable=False)
    title = Column(String, nullable=False)
    summary = Column(Text, nullable=False)
    created_at = Column(DateTime, nullable=False, server_default=func.now())


class Subscriber(Base):
    __tablename__ = "subscribers"
    __table_args__ = (
        CheckConstraint("email <> '' AND email = lower(trim(email))", name="ck_subscribers_normalized_email"),
        CheckConstraint("status IN ('pending', 'active', 'unsubscribed')", name="ck_subscribers_status"),
        CheckConstraint(f"story_count IN {STORY_COUNTS}", name="ck_subscribers_story_count"),
        CheckConstraint("status <> 'active' OR confirmed_at IS NOT NULL", name="ck_subscribers_active_confirmation"),
    )

    id = Column(Integer, Identity(), primary_key=True)
    email = Column(String(254), nullable=False, unique=True)
    status = Column(String(20), nullable=False, server_default="pending")
    story_count = Column(Integer, nullable=False, server_default=str(DEFAULT_STORY_COUNT))
    created_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now())
    confirmed_at = Column(DateTime(timezone=True))


class SubscriberTopic(Base):
    __tablename__ = "subscriber_topics"
    __table_args__ = (
        CheckConstraint(f"topic IN {TOPICS}", name="ck_subscriber_topics_topic"),
    )

    subscriber_id = Column(Integer, ForeignKey("subscribers.id", ondelete="CASCADE"), primary_key=True)
    topic = Column(String(32), primary_key=True)


class SubscriptionToken(Base):
    __tablename__ = "subscription_tokens"
    __table_args__ = (
        CheckConstraint("purpose IN ('confirm', 'manage', 'unsubscribe', 'session')", name="ck_subscription_tokens_purpose"),
        CheckConstraint("expires_at > created_at", name="ck_subscription_tokens_expiry"),
        CheckConstraint("token_hash ~ '^[0-9a-f]{64}$'", name="ck_subscription_tokens_hash").ddl_if(dialect="postgresql"),
        CheckConstraint("signup_preferences IS NULL OR purpose = 'confirm'", name="ck_subscription_tokens_signup_preferences"),
        Index("ix_subscription_tokens_subscriber", "subscriber_id"),
    )

    token_hash = Column(String(64), primary_key=True)
    subscriber_id = Column(Integer, ForeignKey("subscribers.id", ondelete="CASCADE"), nullable=False)
    purpose = Column(String(20), nullable=False)
    created_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now())
    expires_at = Column(DateTime(timezone=True), nullable=False)
    consumed_at = Column(DateTime(timezone=True))
    signup_preferences = Column(JSON().with_variant(JSONB(), "postgresql"))


class SubscriptionRequestLimit(Base):
    __tablename__ = "subscription_request_limits"
    __table_args__ = (
        CheckConstraint("request_count > 0"),
        Index("ix_subscription_request_limits_window", "window_started_at"),
    )

    scope = Column(String(72), primary_key=True)
    window_started_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now())
    request_count = Column(Integer, nullable=False)


class DigestDelivery(Base):
    __tablename__ = "digest_deliveries"
    __table_args__ = (
        UniqueConstraint("subscriber_id", "digest_date", name="uq_digest_deliveries_subscriber_date"),
    )

    id = Column(Integer, Identity(), primary_key=True)
    subscriber_id = Column(Integer, ForeignKey("subscribers.id", ondelete="CASCADE"), nullable=False)
    digest_date = Column(Date, nullable=False)
    created_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now())


class DigestDeliveryAttempt(Base):
    __tablename__ = "digest_delivery_attempts"
    __table_args__ = (
        CheckConstraint("attempt_number > 0", name="ck_digest_delivery_attempts_number"),
        CheckConstraint(
            "status IN ('sending', 'sent', 'failed', 'ambiguous')",
            name="ck_digest_delivery_attempts_status",
        ),
    )

    delivery_id = Column(Integer, ForeignKey("digest_deliveries.id", ondelete="CASCADE"), primary_key=True)
    attempt_number = Column(Integer, primary_key=True)
    status = Column(String(20), nullable=False, server_default="sending")
    started_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now())
    finished_at = Column(DateTime(timezone=True))

