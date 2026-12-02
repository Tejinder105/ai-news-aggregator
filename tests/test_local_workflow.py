import os
import smtplib
import unittest
from contextlib import ExitStack
from datetime import datetime, timedelta, timezone
from unittest.mock import patch

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.agent.curator_agent import RankedArticle
from app.agent.digest_agent import DigestOutput
from app.agent.email_agent import EmailIntroduction
from app.database.models import Base, YouTubeVideo
from app.database.repository import Repository
from app.scrapers.youtube import ChannelVideo
from app.services.email import send_email
from main import main


class LocalWorkflowTest(unittest.TestCase):
    def setUp(self):
        stack = ExitStack()
        self.addCleanup(stack.close)
        engine = create_engine("sqlite://")
        stack.callback(engine.dispose)
        Base.metadata.create_all(engine)
        self.sessions = sessionmaker(bind=engine)
        for module in ("app.runner", "app.services.process_digest", "app.services.process_email"):
            stack.enter_context(patch(f"{module}.Repository", side_effect=lambda: Repository(self.sessions())))
        stack.enter_context(patch("app.runner.YOUTUBE_CHANNELS", ["channel"]))
        self.youtube = stack.enter_context(patch("app.runner.YouTubeScraper")).return_value
        self.openai = stack.enter_context(patch("app.runner.OpenAIScraper")).return_value
        self.anthropic = stack.enter_context(patch("app.runner.AnthropicScraper")).return_value
        for scraper in (self.openai, self.anthropic):
            scraper.get_articles.return_value = []
        self.youtube.get_latest_videos.return_value = []
        self.url = "https://www.youtube.com/watch?v=sample&feature=feed"
        self.summarize = stack.enter_context(patch("app.services.process_digest.DigestAgent")).return_value
        self.summarize.generate_digest.return_value = DigestOutput(
            title="Vector index demo", summary_sentences=["The demo used a vector index.", "It compared two queries."]
        )
        self.rank = stack.enter_context(patch("app.services.process_email.CuratorAgent")).return_value
        self.rank.rank_digests.return_value = [
            RankedArticle(digest_id="youtube:sample", rank=1, relevance_score=9, reasoning="Relevant")
        ]
        stack.enter_context(patch("app.agent.email_agent.create_client"))
        stack.enter_context(patch("app.agent.email_agent.parse_response", return_value=EmailIntroduction(
            greeting="Hey Dave", introduction="Today's digest covers search."
        )))
        stack.enter_context(patch("app.services.email.load_settings"))
        stack.enter_context(patch.dict(os.environ, {
            "MY_EMAIL": "sender@example.com", "DIGEST_RECIPIENT": "reader@example.net",
            "SMTP_HOST": "localhost", "SMTP_PORT": "1025", "SMTP_SECURITY": "none",
            "SMTP_USERNAME": "", "APP_PASSWORD": "",
        }))
        self.smtp_factory = stack.enter_context(patch("app.services.email.smtplib.SMTP"))
        self.smtp = self.smtp_factory.return_value.__enter__.return_value

    def seed_feed(self):
        video = ChannelVideo(
            video_id="sample", url=self.url, title="Vector index demo",
            published_at=datetime.now(timezone.utc) - timedelta(minutes=30),
            description="Demo", transcript="The demo used a vector index.",
        )
        self.youtube.get_latest_videos.return_value = [video, video]

    def test_entry_point_collects_stores_and_sends_multipart_digest(self):
        self.seed_feed()
        result = main(hours=2, top_n=1)
        self.assertTrue(result["success"], result)
        self.youtube.get_latest_videos.assert_called_once_with("channel", hours=2)
        self.summarize.generate_digest.assert_called_once()
        with self.sessions() as session:
            self.assertEqual(session.query(YouTubeVideo).count(), 1)
            self.assertEqual(session.get(YouTubeVideo, "sample").url, self.url)
        self.smtp_factory.assert_called_once_with("localhost", 1025, timeout=30)
        message = self.smtp.send_message.call_args.args[0]
        self.assertEqual(str(message["From"]), "sender@example.com")
        self.assertEqual(str(message["To"]), "reader@example.net")
        self.assertIn(self.url, message.get_body(preferencelist=("plain",)).get_content())
        self.assertIn(self.url.replace("&", "&amp;"), message.get_body().get_content())

    def test_empty_run_skips_email(self):
        result = main(hours=1)
        self.assertTrue(result["success"])
        self.assertTrue(result["email"]["skipped"])
        self.smtp_factory.assert_not_called()

    def test_smtp_failure_is_reported(self):
        self.seed_feed()
        self.smtp.send_message.side_effect = smtplib.SMTPRecipientsRefused({})
        result = main(hours=2)
        self.assertFalse(result["success"])
        self.assertEqual(result["failed_stage"], "email delivery")

    def test_smtp_starttls_authenticates_before_sending(self):
        with patch.dict(os.environ, {
            "SMTP_SECURITY": "starttls", "SMTP_PORT": "587",
            "SMTP_USERNAME": "smtp-user", "APP_PASSWORD": "test-password",
        }):
            send_email("Test digest", "Sample digest.")
        self.smtp_factory.assert_called_once_with("localhost", 587, timeout=30)
        self.assertEqual(
            [call[0] for call in self.smtp.method_calls],
            ["starttls", "login", "send_message"],
        )
        self.smtp.login.assert_called_once_with("smtp-user", "test-password")

    def test_feed_failure_is_distinguished_from_a_successful_empty_run(self):
        self.openai.get_articles.side_effect = OSError("Feed unavailable")
        result = main(hours=1)
        self.assertFalse(result["success"])
        self.assertEqual(result["failed_stage"], "collection")
        self.smtp_factory.assert_not_called()
