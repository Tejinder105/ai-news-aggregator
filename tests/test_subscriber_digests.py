import json
import unittest
from datetime import datetime, timedelta, timezone
from unittest.mock import patch

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.agent.curator_agent import ArticleScore, RankedDigestList
from app.agent.digest_agent import DigestOutput
from app.agent.email_agent import EmailIntroduction
from app.database.models import Base
from app.database.repository import Repository
from app.database.subscription_repository import SubscriptionRepository
from app.services.email import format_digest
from app.services.process_digest import process_digests
from app.services.process_email import generate_subscriber_email_digest


class SubscriberDigestsTest(unittest.TestCase):
    as_of = datetime(2026, 1, 10, tzinfo=timezone.utc)

    def setUp(self):
        engine = create_engine("sqlite://")
        self.addCleanup(engine.dispose)
        Base.metadata.create_all(engine)
        self.sessions = sessionmaker(bind=engine)
        for module in ("process_digest", "process_email"):
            replacement = patch(f"app.services.{module}.Repository", side_effect=lambda: Repository(self.sessions()))
            replacement.start()
            self.addCleanup(replacement.stop)
        with self.sessions.begin() as session:
            subscriptions = SubscriptionRepository(session)
            research = subscriptions.create_pending("researcher@example.com", ["ai-research"], 5)
            coding = subscriptions.create_pending("coder@example.com", ["coding-tools"], 15)
            pending = subscriptions.create_pending("pending@example.com")
            for subscriber in (research, coding):
                subscriber.status = "active"
                subscriber.confirmed_at = self.as_of
            self.research_id, self.coding_id, self.pending_id = research.id, coding.id, pending.id

    def add_story(self, index, *, age=1):
        url = f"https://example.com/story/{index}?source=feed&v=1"
        with self.sessions() as session:
            Repository(session).create_openai_article(
                str(index), f"Story {index}", url, self.as_of - timedelta(hours=age), f"Details {index}",
            )
        return url

    def test_two_readers_rank_one_shared_pool_and_keep_source_links(self):
        urls = {i: self.add_story(i) for i in range(11)}
        self.add_story("old", age=25)
        self.add_story("future", age=-1)
        with self.sessions() as session:
            Repository(session).create_digest("openai", "0", urls[0], "Historical", "Private profile summary")

        def summarize(_client, *, instructions, prompt, output_type):
            self.assertIn("general audience in neutral language", instructions)
            self.assertNotIn("Reader interests", instructions)
            self.assertNotIn("Private profile summary", prompt)
            self.assertEqual(output_type, DigestOutput)
            return DigestOutput(title="Shared " + json.loads(prompt)["row"]["title"],
                                summary_sentences=["First fact.", "Second fact."])

        def rank(_client, *, instructions, prompt, output_type):
            self.assertEqual(output_type, RankedDigestList)
            self.assertNotIn("Private profile summary", prompt)
            self.assertNotIn("@example.com", instructions + prompt)
            prefer_low = "- AI research\n" in instructions
            self.assertNotEqual(prefer_low, "- Coding tools\n" in instructions)
            ids = [line.removeprefix("ID: ") for line in prompt.splitlines() if line.startswith("ID: ")]
            scores = []
            for digest_id in ids:
                index = int(digest_id.rsplit(":", 1)[1])
                scores.append(ArticleScore(digest_id=digest_id, relevance_score=10 - index if prefer_low else index))
            return RankedDigestList(articles=scores)

        with (
            patch("app.services.process_digest.ContentRetriever") as content,
            patch("app.agent.digest_agent.create_client"),
            patch("app.agent.digest_agent.parse_response", side_effect=summarize) as summary_model,
            patch("app.agent.curator_agent.create_client"),
            patch("app.agent.curator_agent.parse_response", side_effect=rank),
            patch("app.agent.email_agent.create_client"),
            patch("app.agent.email_agent.parse_response", return_value=EmailIntroduction(
                greeting="Hey there", introduction="This issue covers AI news.",
            )) as intro_model,
        ):
            content.return_value.enrich.side_effect = lambda _, row: row
            self.assertEqual(process_digests(as_of=self.as_of, shared=True)["processed"], 11)
            self.assertEqual(process_digests(as_of=self.as_of, shared=True)["total"], 0)
            first = generate_subscriber_email_digest(self.research_id, as_of=self.as_of)
            second = generate_subscriber_email_digest(self.coding_id, as_of=self.as_of)

        self.assertEqual(summary_model.call_count, 11)
        self.assertEqual(content.return_value.enrich.call_count, 11)
        self.assertEqual([article.url for article in first.articles], [urls[i] for i in range(5)])
        self.assertEqual([article.url for article in second.articles], [urls[i] for i in reversed(range(11))])
        self.assertEqual((first.top_n, second.top_n), (5, 15))
        self.assertNotIn("Shared Story 10", intro_model.call_args_list[0].kwargs["prompt"])
        self.assertIn("11. Shared Story 0", intro_model.call_args_list[1].kwargs["prompt"])
        text, html = format_digest(first)
        self.assertIn(urls[0], text)
        self.assertIn(urls[0].replace("&", "&amp;"), html)
        self.assertNotIn("Private profile summary", text)

    def test_empty_pool_and_pending_reader_skip_models(self):
        with (
            patch("app.services.process_digest.DigestAgent") as summarizer,
            patch("app.services.process_email.CuratorAgent") as curator,
            patch("app.services.process_email.EmailAgent") as writer,
        ):
            self.assertEqual(process_digests(as_of=self.as_of, shared=True)["total"], 0)
            self.assertEqual(generate_subscriber_email_digest(self.research_id, as_of=self.as_of).articles, [])
            self.assertIsNone(generate_subscriber_email_digest(self.pending_id, as_of=self.as_of))
        summarizer.assert_not_called()
        curator.assert_not_called()
        writer.assert_not_called()

    def test_failed_summary_can_be_retried_and_failed_ranking_does_not_build_email(self):
        url = self.add_story(0)
        with (
            patch("app.services.process_digest.ContentRetriever"),
            patch("app.services.process_digest.DigestAgent") as summarizer,
        ):
            model = summarizer.return_value.generate_digest
            model.side_effect = RuntimeError("Summary provider unavailable")
            self.assertEqual(process_digests(as_of=self.as_of, shared=True)["failed"], 1)
            model.side_effect = None
            model.return_value = DigestOutput(title="Neutral summary", summary_sentences=["Fact one.", "Fact two."])
            self.assertEqual(process_digests(as_of=self.as_of, shared=True)["processed"], 1)

        with self.sessions() as session:
            self.assertEqual(Repository(session).get_recent_shared_digests(as_of=self.as_of)[0]["url"], url)
            self.assertEqual(Repository(session).get_recent_digests(as_of=self.as_of), [])
        with (
            patch("app.services.process_email.CuratorAgent") as curator,
            patch("app.services.process_email.EmailAgent") as writer,
        ):
            curator.return_value.rank_digests.return_value = []
            with self.assertRaisesRegex(ValueError, "Failed to rank"):
                generate_subscriber_email_digest(self.research_id, as_of=self.as_of)
            writer.assert_not_called()
