import unittest
from datetime import datetime, timedelta, timezone

from sqlalchemy import create_engine
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.database.models import Base
from app.database.subscription_repository import SubscriptionRepository
from app.subscriptions import digest_date_for, normalize_email


class SubscriptionTest(unittest.TestCase):
    def test_pending_subscribers_keep_separate_preferences(self):
        engine = create_engine("sqlite://")
        self.addCleanup(engine.dispose)
        Base.metadata.create_all(engine)
        with Session(engine, autoflush=False) as session:
            repo = SubscriptionRepository(session)
            first = repo.create_pending(" Reader@Example.com ", ["agents", "agents"], 5)
            second = repo.create_pending("other@example.com", ["ai-research"], 15)
            self.assertIs(repo.get_by_email("READER@example.com"), first)
            self.assertEqual((first.status, first.story_count, list(repo.get_topics(first.id))),
                             ("pending", 5, ["agents"]))
            self.assertEqual((second.story_count, list(repo.get_topics(second.id))), (15, ["ai-research"]))
            self.assertEqual(list(repo.get_active_subscribers()), [])
            first.status = "active"
            first.confirmed_at = datetime.now(timezone.utc)
            session.flush()
            self.assertEqual(list(repo.get_active_subscribers()), [first])
            with self.assertRaises(IntegrityError), session.begin_nested():
                repo.create_pending(" reader@example.com ")
            self.assertEqual(list(repo.get_topics(first.id)), ["agents"])
            first.status = "unsubscribed"
            session.flush()
            self.assertEqual(list(repo.get_active_subscribers()), [])

    def test_email_normalization_and_utc_digest_date(self):
        self.assertEqual(normalize_email(" Reader+News@Example.com "), "reader+news@example.com")
        for address in ("reader@", "reader example@example.com", "reader@example.com@example.org"):
            with self.subTest(address=address), self.assertRaises(ValueError):
                normalize_email(address)
        offset = timezone(timedelta(hours=5, minutes=30))
        self.assertEqual(digest_date_for(datetime(2026, 1, 2, 1, tzinfo=offset)).isoformat(), "2026-01-01")
        with self.assertRaises(ValueError):
            digest_date_for(datetime(2026, 1, 2))
