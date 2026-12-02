from typing import Optional
from datetime import datetime
import logging
import sys
from pathlib import Path
from urllib.parse import urlsplit

sys.path.insert(0, str(Path(__file__).parent.parent.parent))

from app.agent.digest_agent import DigestAgent
from app.database.repository import Repository
from app.scrapers.content import ContentRetriever

logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s',
    datefmt='%Y-%m-%d %H:%M:%S'
)
logger = logging.getLogger(__name__)


def process_digests(
    limit: Optional[int] = None, *, hours: int = 24, as_of: datetime | None = None, shared: bool = False
) -> dict:
    if hours <= 0:
        raise ValueError("hours must be positive")
    repo = Repository()
    find_articles = repo.get_articles_without_shared_digest if shared else repo.get_articles_without_digest
    save_digest = repo.create_shared_digest if shared else repo.create_digest
    processed = failed = skipped = 0

    with repo.session:
        articles = find_articles(limit=limit, hours=hours, as_of=as_of)
        repo.session.rollback()  # The rows are now plain dictionaries.
        total = len(articles)
        logger.info("Starting digest processing for %d articles", total)
        if not articles:
            return {"total": 0, "processed": 0, "failed": 0, "skipped": 0}

        content = ContentRetriever()
        agent = None
        for index, article in enumerate(articles, 1):
            article_type = article["type"]
            article_id = article["id"]
            row = article["row"]
            logger.info("[%d/%d] Processing %s %s", index, total, article_type, article_id)

            try:
                url = urlsplit(row["url"])
                if url.scheme not in {"http", "https"} or not url.hostname:
                    skipped += 1
                    logger.warning("Skipping %s %s without a valid source URL", article_type, article_id)
                    continue
                if agent is None:
                    agent = DigestAgent(shared=True) if shared else DigestAgent()
                digest_result = agent.generate_digest(
                    article_type=article_type, row=content.enrich(article_type, row)
                )
                digest = save_digest(
                    article_type=article_type,
                    article_id=article_id,
                    url=row["url"],
                    title=digest_result.title,
                    summary=digest_result.summary,
                    published_at=row["published_at"],
                )
                if digest is None:
                    skipped += 1
                else:
                    processed += 1
            except Exception as exc:
                failed += 1
                logger.error("Digest failed for %s %s: %s", article_type, article_id, type(exc).__name__)
            finally:
                repo.session.rollback()

    logger.info(
        "Digest processing finished: %d processed, %d skipped, %d failed",
        processed, skipped, failed,
    )
    return {"total": total, "processed": processed, "failed": failed, "skipped": skipped}


if __name__ == "__main__":
    from argparse import ArgumentParser

    parser = ArgumentParser(description="Generate personalized summaries for recent news")
    parser.add_argument("--hours", type=int, default=24)
    parser.add_argument("--shared", action="store_true", help="Store neutral summaries for subscriber digests")
    args = parser.parse_args()
    result = process_digests(hours=args.hours, shared=args.shared)
    print(f"Total articles: {result['total']}")
    print(f"Processed: {result['processed']}")
    print(f"Failed: {result['failed']}")
    raise SystemExit(int(result["failed"] > 0))

