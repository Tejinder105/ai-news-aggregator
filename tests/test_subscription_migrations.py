import os
import unittest
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from threading import Barrier
from uuid import uuid4

from sqlalchemy import create_engine, inspect, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.database.create_tables import create_tables
from app.database.delivery_repository import DeliveryRepository
from app.database.models import (
    AnthropicArticle, Base, Digest, DigestDelivery, DigestDeliveryAttempt, OpenAIArticle,
    SharedDigest, Subscriber, SubscriberTopic, SubscriptionToken, YouTubeVideo,
)
from app.database.subscription_repository import SubscriptionRepository
from app.subscriptions import DEFAULT_STORY_COUNT, STORY_COUNTS, TOPICS


@unittest.skipUnless(os.getenv("TEST_POSTGRES_URL"), "Set TEST_POSTGRES_URL for PostgreSQL integration tests")
class SubscriptionMigrationTest(unittest.TestCase):
    def setUp(self):
        url = os.environ["TEST_POSTGRES_URL"]
        admin = create_engine(url)
        self.addCleanup(admin.dispose)
        schema = f"subscription_test_{uuid4().hex}"
        with admin.begin() as connection:
            connection.exec_driver_sql(f"CREATE SCHEMA {schema}")
        self.addCleanup(self.drop_schema, admin, schema)
        self.engine = create_engine(url, connect_args={"options": f"-csearch_path={schema}"})
        self.addCleanup(self.engine.dispose)

    @staticmethod
    def drop_schema(engine, schema):
        with engine.begin() as connection:
            connection.exec_driver_sql(f"DROP SCHEMA {schema} CASCADE")

    def test_fresh_schema_and_repeat_migration(self):
        create_tables(self.engine)
        create_tables(self.engine)
        with self.engine.connect() as connection:
            self.assertEqual(
                connection.exec_driver_sql("SELECT version FROM schema_migrations ORDER BY version").scalars().all(),
                [1, 2, 3, 4],
            )
        self.assertEqual(set(inspect(self.engine).get_table_names()), {*Base.metadata.tables, "schema_migrations"})

        with Session(self.engine) as session, session.begin():
            repo = SubscriptionRepository(session)
            subscriber = repo.create_pending(" Reader@Example.com ", TOPICS)
            self.assertEqual(subscriber.story_count, DEFAULT_STORY_COUNT)
            self.assertEqual(set(repo.get_topics(subscriber.id)), set(TOPICS))
            for count in STORY_COUNTS:
                session.add(Subscriber(email=f"raw-{count}@example.com", story_count=count))
            default_subscriber = Subscriber(email="default@example.com")
            session.add(default_subscriber)
            delivery = DigestDelivery(subscriber_id=subscriber.id, digest_date=date(2026, 1, 2))
            session.add(delivery)
            session.flush()
            self.assertEqual(default_subscriber.story_count, DEFAULT_STORY_COUNT)
            expires_at = datetime.now(timezone.utc) + timedelta(hours=1)
            session.add_all([
                DigestDeliveryAttempt(delivery_id=delivery.id, attempt_number=1, status="failed"),
                DigestDeliveryAttempt(delivery_id=delivery.id, attempt_number=2),
                SubscriptionToken(token_hash="a" * 64, subscriber_id=subscriber.id,
                                  purpose="confirm", expires_at=expires_at),
            ])
            session.flush()
            subscriber_id = subscriber.id
            for invalid in (
                Subscriber(email="reader@example.com"),
                Subscriber(email=" Mixed@Example.com "),
                Subscriber(email="invalid-count@example.com", story_count=11),
                Subscriber(email="unconfirmed@example.com", status="active"),
                SubscriberTopic(subscriber_id=subscriber_id, topic="unknown"),
                DigestDelivery(subscriber_id=subscriber_id, digest_date=delivery.digest_date),
                SubscriptionToken(token_hash="raw-token", subscriber_id=subscriber_id,
                                  purpose="confirm", expires_at=expires_at),
            ):
                with self.subTest(model=type(invalid).__name__):
                    with self.assertRaises(IntegrityError), session.begin_nested():
                        session.add(invalid)
                        session.flush()

    def test_concurrent_delivery_claims_allow_only_one_worker(self):
        create_tables(self.engine)
        with Session(self.engine) as session, session.begin():
            subscriber = SubscriptionRepository(session).create_pending("concurrent@example.com")
            subscriber.status = "active"
            subscriber.confirmed_at = datetime.now(timezone.utc)
            subscriber_id = subscriber.id

        start = Barrier(2)
        digest_date = date(2026, 1, 2)

        def claim():
            with Session(self.engine) as session, session.begin():
                start.wait(timeout=5)
                return DeliveryRepository(session).claim(subscriber_id, digest_date)

        with ThreadPoolExecutor(max_workers=2) as workers:
            outcomes = [workers.submit(claim) for _ in range(2)]
            claims = [result for future in outcomes if (result := future.result(timeout=10)[0])]
        self.assertEqual(len(claims), 1)
        self.assertEqual(claims[0].attempt_number, 1)
        with Session(self.engine) as session:
            attempts = session.scalars(select(DigestDeliveryAttempt)).all()
            self.assertEqual([attempt.status for attempt in attempts], ["sending"])

    def test_existing_digest_is_preserved_for_both_news_schema_versions(self):
        for legacy in (True, False):
            with self.subTest(legacy=legacy):
                # Each schema version gets an independent database namespace.
                schema = f"subscription_test_{uuid4().hex}"
                url = self.engine.url
                admin = create_engine(url)
                self.addCleanup(admin.dispose)
                with admin.begin() as connection:
                    connection.exec_driver_sql(f"CREATE SCHEMA {schema}")
                self.addCleanup(self.drop_schema, admin, schema)
                engine = create_engine(url, connect_args={"options": f"-csearch_path={schema}"})
                self.addCleanup(engine.dispose)
                self.check_upgrade(engine, legacy)

    def test_portal_upgrade_preserves_phase_one_subscribers_and_tokens(self):
        phase_one = Path(__file__).resolve().parents[1] / "app/database/migrations/0002_subscriptions.sql"
        with self.engine.begin() as connection:
            news_tables = [model.__table__ for model in (YouTubeVideo, OpenAIArticle, AnthropicArticle, Digest)]
            Base.metadata.create_all(connection, tables=news_tables)
            connection.exec_driver_sql(
                "CREATE TABLE schema_migrations (version integer PRIMARY KEY, "
                "applied_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP)"
            )
            connection.exec_driver_sql(phase_one.read_text(encoding="utf-8"))
            connection.exec_driver_sql("INSERT INTO schema_migrations (version) VALUES (1), (2)")
            subscriber_id = connection.exec_driver_sql(
                "INSERT INTO subscribers (email, story_count) VALUES ('existing@example.com', 15) RETURNING id"
            ).scalar_one()
            connection.exec_driver_sql(
                "INSERT INTO subscription_tokens (token_hash, subscriber_id, purpose, expires_at) "
                "VALUES (%s, %s, 'confirm', now() + interval '1 hour')", ("a" * 64, subscriber_id)
            )
        create_tables(self.engine)
        with Session(self.engine) as session:
            self.assertEqual(session.get(Subscriber, subscriber_id).story_count, 15)
            self.assertIsNone(session.get(SubscriptionToken, "a" * 64).signup_preferences)

    def check_upgrade(self, engine, legacy):
        with engine.begin() as connection:
            tables = [model.__table__ for model in (YouTubeVideo, OpenAIArticle, AnthropicArticle)]
            if not legacy:
                tables.append(Digest.__table__)
            Base.metadata.create_all(connection, tables=tables)
            if legacy:
                connection.exec_driver_sql(
                    "CREATE TABLE digests (id varchar PRIMARY KEY, article_type varchar NOT NULL, "
                    "article_id varchar NOT NULL, url varchar NOT NULL, title varchar NOT NULL, "
                    "summary text NOT NULL, created_at timestamp)"
                )
            connection.exec_driver_sql(
                "INSERT INTO openai_articles (guid, title, url, published_at) "
                "VALUES ('story', 'Title', 'https://example.com', '2026-01-01')"
            )
            connection.exec_driver_sql(
                "INSERT INTO digests (id, article_type, article_id, url, title, summary) "
                "VALUES ('openai:story', 'openai', 'story', 'https://example.com', 'Title', 'Summary')"
            )
        create_tables(engine)
        with Session(engine) as session:
            self.assertEqual(session.scalar(select(OpenAIArticle.title)), "Title")
            digest = session.get(Digest, "openai:story")
            self.assertEqual((digest.summary, digest.openai_article_id), ("Summary", "story"))
            self.assertIsNone(session.get(SharedDigest, digest.id))
            session.add(SharedDigest(
                id=digest.id, article_type="openai", article_id="story",
                url=digest.url, title="Neutral title", summary="Neutral summary",
            ))
            session.flush()
            self.assertEqual(session.get(SharedDigest, digest.id).openai_article_id, "story")
            with self.assertRaises(IntegrityError), session.begin_nested():
                session.add(SharedDigest(
                    id="openai:missing", article_type="openai", article_id="missing",
                    url=digest.url, title="Invalid source", summary="Invalid source",
                ))
                session.flush()
