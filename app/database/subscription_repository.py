from collections.abc import Iterable, Sequence

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.subscriptions import DEFAULT_STORY_COUNT, STORY_COUNTS, TOPICS, normalize_email

from .models import Subscriber, SubscriberTopic


class SubscriptionRepository:
    """Subscription storage. Callers own the session and transaction."""

    def __init__(self, session: Session):
        self.session = session

    def create_pending(
        self, email: str, topics: Iterable[str] = (), story_count: int = DEFAULT_STORY_COUNT
    ) -> Subscriber:
        selected = set(topics)
        if not selected.issubset(TOPICS):
            raise ValueError("Unknown subscription topic")
        if type(story_count) is not int or story_count not in STORY_COUNTS:
            raise ValueError("Unsupported story count")

        subscriber = Subscriber(email=normalize_email(email), story_count=story_count)
        self.session.add(subscriber)
        self.session.flush()
        self.session.add_all(
            SubscriberTopic(subscriber_id=subscriber.id, topic=topic) for topic in sorted(selected)
        )
        self.session.flush()
        return subscriber

    def get_by_email(self, email: str) -> Subscriber | None:
        return self.session.scalar(select(Subscriber).where(Subscriber.email == normalize_email(email)))

    def get_topics(self, subscriber_id: int) -> Sequence[str]:
        return self.session.scalars(
            select(SubscriberTopic.topic)
            .where(SubscriberTopic.subscriber_id == subscriber_id)
            .order_by(SubscriberTopic.topic)
        ).all()

    def get_active_subscribers(self) -> Sequence[Subscriber]:
        return self.session.scalars(
            select(Subscriber)
            .where(Subscriber.status == "active", Subscriber.confirmed_at.is_not(None))
            .order_by(Subscriber.id)
        ).all()

    def get_active_subscriber(self, subscriber_id: int) -> Subscriber | None:
        return self.session.scalar(
            select(Subscriber).where(
                Subscriber.id == subscriber_id,
                Subscriber.status == "active",
                Subscriber.confirmed_at.is_not(None),
            )
        )
