"""Run the real scheduled entry point with deterministic sources and model output."""

import os
from datetime import datetime, timedelta, timezone
from unittest.mock import patch

from sqlalchemy import delete

from app.agent.curator_agent import RankedArticle
from app.agent.digest_agent import DigestOutput
from app.agent.email_agent import EmailIntroduction
from app.cron import main
from app.database.connection import get_session
from app.database.models import OpenAIArticle, SharedDigest
from app.database.repository import Repository

ids = [f"staging-{os.environ['STAGING_TEST_TAG']}-{index}" for index in range(6)]
topics = ("AI agents", "AI research") * 3
run_at = datetime.now(timezone.utc) + timedelta(days=int(os.environ["STAGING_TEST_DAY"]))


class RunClock(datetime):
    @classmethod
    def now(cls, tz=None):
        return run_at.astimezone(tz) if tz else run_at.replace(tzinfo=None)


def collect(hours):
    with get_session() as session:
        articles = [
            {
                "guid": guid,
                "title": f"{topic} story {index}",
                "url": f"https://example.test/{guid}",
                "published_at": (run_at - timedelta(minutes=index + 1)).replace(tzinfo=None),
            }
            for index, (guid, topic) in enumerate(zip(ids, topics))
        ]
        Repository(session).bulk_create_openai_articles(articles)
    return {"youtube": [], "openai": articles, "anthropic": []}


def rank(agent, digests):
    topic = agent.user_profile["interests"][0]
    ordered = sorted(digests, key=lambda digest: topic not in digest["title"])
    return [
        RankedArticle(digest_id=digest["id"], rank=index, relevance_score=9)
        for index, digest in enumerate(ordered, 1)
    ]


if __name__ == "__main__":
    try:
        with (
            patch("app.daily_runner.datetime", RunClock),
            patch("app.daily_runner.run_scrapers", side_effect=collect),
            patch("app.scrapers.content.ContentRetriever.enrich", side_effect=lambda _, row: row),
            patch("app.agent.digest_agent.create_client"),
            patch("app.agent.digest_agent.DigestAgent.generate_digest", side_effect=lambda article_type, row: (
                DigestOutput(title=row["title"], summary_sentences=["A new result was reported.", "The source has details."])
            )),
            patch("app.agent.curator_agent.create_client"),
            patch("app.agent.curator_agent.CuratorAgent.rank_digests", autospec=True, side_effect=rank),
            patch("app.agent.email_agent.create_client"),
            patch("app.agent.email_agent.EmailAgent.generate_introduction", return_value=EmailIntroduction(
                greeting="Hey there", introduction="Here are your stories.",
            )),
        ):
            status = main()
    finally:
        with get_session() as session, session.begin():
            session.execute(delete(SharedDigest).where(SharedDigest.article_id.in_(ids), SharedDigest.article_type == "openai"))
            session.execute(delete(OpenAIArticle).where(OpenAIArticle.guid.in_(ids)))
    raise SystemExit(status)
