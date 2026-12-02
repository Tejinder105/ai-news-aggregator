import logging
from datetime import date, datetime, timedelta, timezone
from hashlib import sha256
from secrets import token_urlsafe
from urllib.parse import urlencode

from sqlalchemy.orm import Session

from app.database.connection import get_session
from app.database.delivery_repository import DeliveryRepository, Outcome
from app.database.models import SubscriptionToken
from app.database.subscription_repository import SubscriptionRepository
from app.services.email import AmbiguousDeliveryError, SubscriptionLinks, format_digest, send_email
from app.services.process_email import generate_subscriber_email_digest
from app.settings import portal_origin
from app.subscriptions import digest_date_for

logger = logging.getLogger(__name__)


def _create_links(session: Session, subscriber_id: int, origin: str) -> SubscriptionLinks:
    def issue(purpose: str, days: int) -> str:
        token = token_urlsafe(32)
        session.add(SubscriptionToken(
            token_hash=sha256(token.encode("ascii")).hexdigest(),
            subscriber_id=subscriber_id,
            purpose=purpose,
            expires_at=datetime.now(timezone.utc) + timedelta(days=days),
        ))
        return f"{origin}/email-link?{urlencode({'purpose': purpose, 'token': token})}"

    return SubscriptionLinks(manage=issue("manage", 7), unsubscribe=issue("unsubscribe", 30))


def send_subscriber_digests(
    hours: int = 24, *, as_of: datetime | None = None,
    allowed_recipients: frozenset[str] | None = None,
) -> dict:
    if hours <= 0:
        raise ValueError("hours must be positive")
    as_of = datetime.now(timezone.utc) if as_of is None else as_of
    digest_date = digest_date_for(as_of)
    with get_session() as session:
        subscriber_ids = [
            subscriber.id for subscriber in SubscriptionRepository(session).get_active_subscribers()
            if allowed_recipients is None or subscriber.email in allowed_recipients
        ]
    origin = portal_origin() if subscriber_ids else ""

    counts = dict.fromkeys(("sent", "already_sent", "skipped", "failed", "ambiguous", "unresolved"), 0)
    for subscriber_id in subscriber_ids:
        try:
            status = _deliver_one(subscriber_id, hours, as_of, digest_date, origin, allowed_recipients)
        except Exception as exc:
            logger.error("Subscriber %d delivery could not be completed: %s", subscriber_id, type(exc).__name__)
            status = "failed"
        counts[status] += 1

    success = not any(counts[key] for key in ("failed", "ambiguous", "unresolved"))
    result = {"success": success, "subscribers": len(subscriber_ids), **counts}
    if not success:
        result.update(stage="email delivery", error="One or more subscriber deliveries failed or need reconciliation")
    return result


def _blocked_status(status: str) -> str:
    return {"sent": "already_sent", "sending": "unresolved", "ambiguous": "ambiguous", "inactive": "skipped"}[status]


def _deliver_one(
    subscriber_id: int, hours: int, as_of: datetime, digest_date: date, origin: str,
    allowed_recipients: frozenset[str] | None,
) -> str:
    with get_session() as session:
        previous = DeliveryRepository(session).latest_status(subscriber_id, digest_date)
    if previous not in (None, "failed"):
        return _blocked_status(previous)

    digest = generate_subscriber_email_digest(subscriber_id, hours=hours, as_of=as_of)
    if digest is None or not digest.articles:
        return "skipped"

    with get_session() as session, session.begin():
        delivery = DeliveryRepository(session)
        claim, status = delivery.claim(subscriber_id, digest_date)
        if claim is None:
            return _blocked_status(status)
        links = _create_links(session, subscriber_id, origin)

    with get_session() as session, session.begin():
        delivery = DeliveryRepository(session)
        # Use the same subscriber row lock as the portal so a completed unsubscribe wins before any send.
        subscriber = delivery.lock_active(subscriber_id)
        if subscriber is None or (allowed_recipients is not None and subscriber.email not in allowed_recipients):
            delivery.finish(claim, "failed")
            return "skipped"

        outcome: Outcome = "sent"
        try:
            body_text, body_html = format_digest(digest, links=links)
            send_email(
                subject=f"Daily AI News Digest - {digest_date}",
                body_text=body_text, body_html=body_html, recipient=subscriber.email,
            )
        except AmbiguousDeliveryError:
            outcome = "ambiguous"
        except (ValueError, OSError) as exc:
            logger.warning("Subscriber %d delivery failed: %s", subscriber_id, type(exc).__name__)
            outcome = "failed"
        except Exception:
            outcome = "ambiguous"
        delivery.finish(claim, outcome)
    return outcome
