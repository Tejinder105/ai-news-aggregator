import logging
from datetime import datetime, timezone

from sqlalchemy.exc import SQLAlchemyError

from app.runner import run_scrapers
from app.services.process_digest import process_digests
from app.services.process_email import send_digest_email
from app.services.subscriber_delivery import send_subscriber_digests

logger = logging.getLogger(__name__)


def run_daily_pipeline(
    hours: int = 24, top_n: int = 10, *, subscribers: bool = False,
    allowed_recipients: frozenset[str] | None = None,
) -> dict:
    if hours <= 0 or top_n <= 0:
        raise ValueError("hours and top_n must be positive")

    start_time = datetime.now(timezone.utc)
    results = {
        "start_time": start_time.isoformat(),
        "scraping": {},
        "digests": {},
        "email": {},
        "success": False,
    }
    stage = "collection"
    try:
        logger.info("Collecting and storing news for the last %d hours", hours)
        collected = run_scrapers(hours=hours)
        results["scraping"] = {source: len(collected[source]) for source in ("youtube", "openai", "anthropic")}
        if collection_errors := collected.get("errors"):
            results["collection_errors"] = collection_errors

        stage = "content processing"
        if subscribers:
            digests = process_digests(hours=hours, as_of=start_time, shared=True)
        else:
            digests = process_digests(hours=hours, as_of=start_time)
        results["digests"] = digests

        stage = "digest generation"
        if subscribers:
            email = send_subscriber_digests(hours=hours, as_of=start_time, allowed_recipients=allowed_recipients)
        else:
            email = send_digest_email(hours=hours, top_n=top_n, as_of=start_time)
        results["email"] = email
        if not email["success"]:
            results["failed_stage"] = email["stage"]
            results["error"] = email["error"]
        elif digests["failed"]:
            results["failed_stage"] = "content processing"
            results["error"] = f"{digests['failed']} item(s) could not be summarized"
        elif collection_errors:
            results["failed_stage"] = "collection"
            results["error"] = "One or more feeds could not be collected"
        else:
            results["success"] = True
    except Exception as exc:
        results["failed_stage"] = "storage" if isinstance(exc, SQLAlchemyError) else stage
        results["error"] = str(exc) if isinstance(exc, ValueError) else type(exc).__name__

    end_time = datetime.now(timezone.utc)
    results["end_time"] = end_time.isoformat()
    results["duration_seconds"] = (end_time - start_time).total_seconds()
    if not results["success"]:
        logger.error("Pipeline incomplete at %s: %s", results["failed_stage"], results["error"])
    logger.info("Collected: %s | Digests: %s | Email: %s", results["scraping"], results["digests"], results["email"])
    return results
