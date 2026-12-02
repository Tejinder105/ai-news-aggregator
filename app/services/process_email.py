import logging
from datetime import datetime, timezone
from smtplib import SMTPException
from app.agent.email_agent import EmailAgent, EmailIntroduction, RankedArticleDetail, EmailDigestResponse
from app.agent.curator_agent import CuratorAgent
from app.profiles.user_profile import USER_PROFILE
from app.database.repository import Repository
from app.services.email import format_digest, is_source_url, send_email

logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s',
    datefmt='%Y-%m-%d %H:%M:%S'
)
logger = logging.getLogger(__name__)


def generate_email_digest(
    hours: int = 24, top_n: int = 10, *, as_of: datetime | None = None
) -> EmailDigestResponse:
    if hours <= 0 or top_n <= 0:
        raise ValueError("hours and top_n must be positive")
    repo = Repository()
    with repo.session:
        digests = repo.get_recent_digests(hours=hours, as_of=as_of)
    digests_by_id = {digest["id"]: digest for digest in digests if is_source_url(digest["url"])}
    if not digests_by_id:
        return EmailDigestResponse(
            introduction=EmailIntroduction(
                greeting=f"Hey {USER_PROFILE['name']}",
                introduction="No news digests were available for this period.",
            ),
            articles=[],
            total_ranked=0,
            top_n=top_n,
        )

    ranked_articles = CuratorAgent(USER_PROFILE).rank_digests(list(digests_by_id.values()))
    article_details = []
    for ranked in sorted(ranked_articles, key=lambda item: item.rank):
        digest = digests_by_id.pop(ranked.digest_id, None)
        if digest is None:
            continue
        article_details.append(RankedArticleDetail(
            **ranked.model_dump(),
            title=digest["title"],
            summary=digest["summary"],
            url=digest["url"],
            article_type=digest["article_type"],
        ))
    if not article_details:
        raise ValueError("Failed to rank articles")

    return EmailAgent(USER_PROFILE).create_email_digest_response(
        ranked_articles=article_details,
        total_ranked=len(article_details),
        limit=top_n,
    )


def send_digest_email(hours: int = 24, top_n: int = 10, *, as_of: datetime | None = None) -> dict:
    try:
        result = generate_email_digest(hours=hours, top_n=top_n, as_of=as_of)
    except ValueError as exc:
        return {"success": False, "stage": "digest generation", "error": str(exc)}

    if not result.articles:
        logger.info("Skipping email because no digests are available")
        return {"success": True, "skipped": True, "articles_count": 0}

    subject = f"Daily AI News Digest - {(as_of or datetime.now(timezone.utc)):%Y-%m-%d}"
    try:
        body_text, body_html = format_digest(result)
        send_email(subject=subject, body_text=body_text, body_html=body_html)
    except (SMTPException, OSError, ValueError) as exc:
        error = str(exc) if isinstance(exc, ValueError) else type(exc).__name__
        return {"success": False, "stage": "email delivery", "error": error}

    logger.info("Email sent successfully with %d articles", len(result.articles))
    return {"success": True, "subject": subject, "articles_count": len(result.articles)}


if __name__ == "__main__":
    result = send_digest_email(hours=24, top_n=10)
    if result.get("skipped"):
        print("No digests available. Email skipped.")
    elif result["success"]:
        print("\n=== Email Digest Sent ===")
        print(f"Subject: {result['subject']}")
        print(f"Articles: {result['articles_count']}")
    else:
        print(f"Error: {result['error']}")

