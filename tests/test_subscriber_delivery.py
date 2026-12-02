import os
import smtplib
import unittest
from datetime import datetime, timezone
from hashlib import sha256
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker

from app.agent.email_agent import EmailDigestResponse, EmailIntroduction, RankedArticleDetail
from app.database.delivery_repository import DeliveryRepository
from app.database.models import Base, Subscriber, SubscriptionToken
from app.database.subscription_repository import SubscriptionRepository
from app.services import subscriber_delivery
from app.services.email import AmbiguousDeliveryError, send_email
from main import main


class SubscriberDeliveryTest(unittest.TestCase):
    as_of = datetime(2026, 1, 10, tzinfo=timezone.utc)

    def setUp(self):
        engine = create_engine("sqlite://")
        self.addCleanup(engine.dispose)
        Base.metadata.create_all(engine)
        self.sessions = sessionmaker(bind=engine, autoflush=False)
        with self.sessions.begin() as session:
            repo = SubscriptionRepository(session)
            first = repo.create_pending("first@example.com")
            second = repo.create_pending("second@example.com")
            repo.create_pending("pending@example.com")
            for subscriber in (first, second):
                subscriber.status = "active"
                subscriber.confirmed_at = self.as_of
            self.first_id, self.second_id = first.id, second.id
        for name, value in (("get_session", self.sessions), ("portal_origin", lambda: "https://digest.example.com")):
            replace = patch.object(subscriber_delivery, name, value)
            replace.start()
            self.addCleanup(replace.stop)
        generate = patch.object(subscriber_delivery, "generate_subscriber_email_digest", side_effect=self.digest_for)
        self.generate = generate.start()
        self.addCleanup(generate.stop)

    def digest_for(self, subscriber_id, **_):
        return EmailDigestResponse(
            introduction=EmailIntroduction(greeting="Hey there", introduction="Daily stories."),
            articles=[RankedArticleDetail(
                digest_id=f"openai:{subscriber_id}", rank=1, relevance_score=9, title=f"Story {subscriber_id}",
                summary="Two facts.", url=f"https://example.com/{subscriber_id}?a=1&b=2", article_type="openai",
            )],
            total_ranked=1, top_n=5,
        )

    def run_delivery(self):
        return subscriber_delivery.send_subscriber_digests(as_of=self.as_of)

    def test_definite_smtp_failure_allows_retry_and_does_not_block_other_reader(self):
        with patch.object(subscriber_delivery, "send_email", side_effect=[
            smtplib.SMTPRecipientsRefused({}), None, None,
        ]) as sender:
            first_run = self.run_delivery()
            self.assertFalse(first_run["success"])
            self.assertEqual((first_run["failed"], first_run["sent"]), (1, 1))
            second_run = self.run_delivery()
            self.assertTrue(second_run["success"])
            self.assertEqual((second_run["sent"], second_run["already_sent"]), (1, 1))

        self.assertEqual([call.kwargs["recipient"] for call in sender.call_args_list], [
            "first@example.com", "second@example.com", "first@example.com",
        ])
        for call, subscriber_id in zip(sender.call_args_list, (self.first_id, self.second_id, self.first_id)):
            self.assertIn(f"https://example.com/{subscriber_id}?a=1&b=2", call.kwargs["body_text"])
            links = [line.split(": ", 1)[1] for line in call.kwargs["body_text"].splitlines()
                     if line.startswith(("Manage preferences: ", "Unsubscribe: "))]
            self.assertEqual(len(links), 2)
            for purpose, url in zip(("manage", "unsubscribe"), links):
                query = parse_qs(urlsplit(url).query)
                self.assertEqual(query["purpose"], [purpose])
                token = query["token"][0]
                self.assertEqual(len(token), 43)
                self.assertIn(url.replace("&", "&amp;"), call.kwargs["body_html"])
                with self.sessions() as session:
                    row = session.get(SubscriptionToken, sha256(token.encode("ascii")).hexdigest())
                    self.assertEqual((row.subscriber_id, row.purpose), (subscriber_id, purpose))
        self.assertEqual(self.generate.call_count, 3)

    def test_ambiguous_smtp_and_unfinished_claims_are_never_resent(self):
        with self.sessions.begin() as session:
            claim, _ = DeliveryRepository(session).claim(self.second_id, self.as_of.date())
            self.assertIsNotNone(claim)
        with patch.object(subscriber_delivery, "send_email", side_effect=AmbiguousDeliveryError) as sender:
            for _ in range(2):
                result = self.run_delivery()
                self.assertFalse(result["success"])
                self.assertEqual((result["ambiguous"], result["unresolved"]), (1, 1))
            sender.assert_called_once()
        self.assertEqual(self.generate.call_count, 1)

    def test_unsubscribe_between_claim_and_send_skips_recipient(self):
        create_links = subscriber_delivery._create_links

        def unsubscribe_first(session, subscriber_id, origin):
            if subscriber_id == self.first_id:
                session.get(Subscriber, subscriber_id).status = "unsubscribed"
            return create_links(session, subscriber_id, origin)

        with (
            patch.object(subscriber_delivery, "_create_links", side_effect=unsubscribe_first),
            patch.object(subscriber_delivery, "send_email") as sender,
        ):
            result = self.run_delivery()
            self.assertEqual((result["skipped"], result["sent"]), (1, 1))
            sender.assert_called_once()
            self.assertEqual(sender.call_args.kwargs["recipient"], "second@example.com")

    def test_main_selects_subscriber_processing_and_delivery(self):
        with (
            patch("app.daily_runner.run_scrapers", return_value={"youtube": [], "openai": [], "anthropic": []}),
            patch("app.daily_runner.process_digests", return_value={"failed": 0}) as summarize,
            patch("app.daily_runner.send_subscriber_digests", return_value={"success": True}) as deliver,
            patch("app.daily_runner.send_digest_email") as legacy,
        ):
            self.assertTrue(main(hours=12, subscribers=True)["success"])
            summarize.assert_called_once_with(hours=12, as_of=deliver.call_args.kwargs["as_of"], shared=True)
            legacy.assert_not_called()

    def test_staging_allowlist_excludes_other_confirmed_readers(self):
        with patch.object(subscriber_delivery, "send_email") as sender:
            result = subscriber_delivery.send_subscriber_digests(
                as_of=self.as_of, allowed_recipients=frozenset({"second@example.com", "unconfirmed@example.com"}),
            )
        self.assertEqual((result["subscribers"], result["sent"]), (1, 1))
        sender.assert_called_once()
        self.assertEqual(sender.call_args.kwargs["recipient"], "second@example.com")

    def test_smtp_acceptance_boundary_and_explicit_single_recipient(self):
        smtp_settings = {"MY_EMAIL": "sender@example.com", "DIGEST_RECIPIENT": "legacy@example.com",
                         "SMTP_SECURITY": "none", "SMTP_PORT": "1025", "APP_PASSWORD": "", "SMTP_USERNAME": ""}
        with (
            patch.dict(os.environ, smtp_settings),
            patch("app.services.email.load_settings"),
            patch("app.services.email.smtplib.SMTP") as smtp,
        ):
            smtp_context = smtp.return_value
            client = smtp_context.__enter__.return_value
            client.send_message.side_effect = smtplib.SMTPServerDisconnected
            with self.assertRaises(AmbiguousDeliveryError):
                send_email("Digest", "text", recipient="first@example.com")
            client.send_message.side_effect = smtplib.SMTPDataError(451, b"rejected")
            with self.assertRaises(smtplib.SMTPDataError):
                send_email("Digest", "text", recipient="first@example.com")
            client.send_message.side_effect = None
            smtp_context.__exit__.side_effect = smtplib.SMTPResponseException(500, b"quit failed")
            send_email("Digest", "text", recipient="first@example.com")
            message = client.send_message.call_args.args[0]
            self.assertEqual(str(message["To"]), "first@example.com")
            self.assertIsNone(message["Cc"])
            self.assertIsNone(message["Bcc"])
