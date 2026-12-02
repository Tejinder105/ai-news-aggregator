import json
import os
import unittest
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import Mock, patch

import httpx
from openai import OpenAI
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.agent.curator_agent import RankedArticle
from app.database.models import Base
from app.database.repository import Repository
from app.scrapers.content import ContentRetriever
from app.services.process_digest import process_digests
from app.services.process_email import generate_email_digest, send_digest_email


class DigestPipelineTest(unittest.TestCase):
    def setUp(self):
        engine = create_engine("sqlite://")
        self.addCleanup(engine.dispose)
        Base.metadata.create_all(engine)
        sessions = sessionmaker(bind=engine)
        self.repo = lambda: Repository(sessions())
        for module in ("process_digest", "process_email"):
            mock = patch(f"app.services.{module}.Repository", side_effect=self.repo)
            mock.start()
            self.addCleanup(mock.stop)
        self.as_of = datetime(2026, 1, 10, tzinfo=timezone.utc)

    def test_window_content_personalization_and_original_urls(self):
        video_url = "https://www.youtube.com/watch?v=sample"
        article_url = "https://openai.com/news/sample/?ref=feed"
        recent = self.as_of - timedelta(hours=1)
        repo = self.repo()
        with repo.session:
            repo.create_youtube_video("video", "Retrieval demo", video_url, "channel", recent)
            repo.create_openai_article("article", "Research update", article_url, recent, "The study compared two methods.")
            repo.create_anthropic_article("failed", "Sample report", "https://anthropic.com/news/report", recent)
            repo.create_openai_article("old", "Old item", article_url, self.as_of - timedelta(days=3))
            repo.create_digest("openai", "old", article_url, "Old item", "An old summary.")
            repo.create_openai_article("future", "Future item", article_url, self.as_of + timedelta(hours=1))

        retriever = ContentRetriever()
        retriever.youtube = Mock()
        retriever.youtube.get_transcript.return_value = SimpleNamespace(text="The demo used a vector index.")
        retriever.converter = Mock()
        retriever.converter.convert.side_effect = OSError("Article inaccessible")
        requests = []

        def response(request):
            payload = json.loads(request.content)
            self.assertEqual(payload["model"], "openrouter/free")
            self.assertEqual(request.url.host, "openrouter.ai")
            schema = payload["text"]["format"]["name"]
            requests.append(schema)
            truncated = False
            if schema == "DigestOutput":
                self.assertIn("Retrieval-Augmented Generation", payload["instructions"])
                record = json.loads(payload["input"])
                if record["source_type"] == "anthropic":
                    return httpx.Response(503, json={"error": {"message": "Service unavailable"}})
                if record["source_type"] == "youtube":
                    self.assertEqual(record["row"]["transcript"], "The demo used a vector index.")
                else:
                    self.assertEqual(record["row"]["description"], "The study compared two methods.")
                output = {"title": record["row"]["title"], "summary_sentences": ["First fact.", "Second fact."]}
            elif schema == "RankedDigestList":
                self.assertNotIn("openai:old", payload["input"])
                self.assertNotIn("openai:future", payload["input"])
                properties = payload["text"]["format"]["schema"]["$defs"]["ArticleScore"]["properties"]
                self.assertEqual(set(properties), {"digest_id", "relevance_score"})
                truncated = requests.count(schema) == 1
                output = {"articles": [
                    {"digest_id": "youtube:video", "relevance_score": 8},
                    {"digest_id": "invented", "relevance_score": 10},
                    {"digest_id": "openai:article", "relevance_score": 9},
                    {"digest_id": "openai:article", "relevance_score": 7},
                ]}
            else:
                output = {"greeting": "Hey Dave", "introduction": "Two updates for today."}
            return httpx.Response(200, json={"status": "completed", "output": [
                {"type": "message", "role": "assistant", "content": [
                    {"type": "output_text", "text": '{"articles":[{"digest_id":"youtube:' if truncated else json.dumps(output)}
                ]}
            ]})

        with httpx.Client(transport=httpx.MockTransport(response)) as http_client:
            with patch.dict(os.environ, {"OPENROUTER_API_KEY": "test-key"}), patch(
                "app.agent.openrouter.OpenAI",
                side_effect=lambda **kwargs: OpenAI(http_client=http_client, max_retries=0, **kwargs),
            ), patch("app.services.process_digest.ContentRetriever", return_value=retriever):
                stats = process_digests(hours=24, as_of=self.as_of)
                digest = generate_email_digest(hours=24, as_of=self.as_of)

        self.assertEqual(stats, {"total": 3, "processed": 2, "failed": 1, "skipped": 0})
        self.assertEqual(requests.count("DigestOutput"), 3)
        self.assertEqual(requests.count("RankedDigestList"), 2)
        self.assertEqual(digest.total_ranked, 2)
        self.assertEqual([article.url for article in digest.articles], [article_url, video_url])
        self.assertIn(article_url, digest.to_markdown())
        self.assertIn(video_url, digest.to_markdown())

    def test_missing_transcript_uses_stored_description(self):
        retriever = ContentRetriever()
        retriever.youtube = Mock()
        retriever.youtube.get_transcript.return_value = None
        row = {"video_id": "video", "transcript": None, "description": "A short video description."}
        self.assertEqual(retriever.enrich("youtube", row), row)

    def test_empty_collection_skips_model_and_delivery(self):
        with patch("app.agent.openrouter.OpenAI") as model, patch("app.services.process_email.send_email") as send:
            self.assertEqual(process_digests(hours=24, as_of=self.as_of)["total"], 0)
            self.assertEqual(generate_email_digest(hours=24, as_of=self.as_of).articles, [])
            self.assertTrue(send_digest_email(hours=24, as_of=self.as_of)["skipped"])
        model.assert_not_called()
        send.assert_not_called()

    def test_ranking_failure_skips_delivery_and_intro_failure_keeps_articles(self):
        url = "https://anthropic.com/news/report"
        repo = self.repo()
        with repo.session:
            repo.create_anthropic_article("report", "Sample report", url, self.as_of)
            repo.create_digest("anthropic", "report", url, "Sample report", "The report describes a test.")

        with patch("app.services.process_email.CuratorAgent") as curator, patch(
            "app.services.process_email.send_email"
        ) as send:
            curator.return_value.rank_digests.return_value = []
            result = send_digest_email(hours=24, as_of=self.as_of)
            self.assertFalse(result["success"])
            send.assert_not_called()

            curator.return_value.rank_digests.return_value = [
                RankedArticle(digest_id="anthropic:report", rank=1, relevance_score=8, reasoning="Relevant"),
            ]
            with patch("app.agent.email_agent.create_client"), patch(
                "app.agent.email_agent.parse_response", side_effect=RuntimeError("API unavailable")
            ):
                digest = generate_email_digest(hours=24, as_of=self.as_of)
            self.assertEqual(digest.articles[0].url, url)
            self.assertIn("ranked by relevance", digest.introduction.introduction)
