from dataclasses import dataclass
from datetime import date, datetime, timezone
from typing import Literal

from sqlalchemy import select
from sqlalchemy.orm import Session

from .models import DigestDelivery, DigestDeliveryAttempt, Subscriber

Outcome = Literal["sent", "failed", "ambiguous"]


@dataclass(frozen=True)
class DeliveryClaim:
    delivery_id: int
    attempt_number: int


class DeliveryRepository:
    """Delivery operations. The caller owns the transaction."""

    def __init__(self, session: Session):
        self.session = session

    def lock_active(self, subscriber_id: int) -> Subscriber | None:
        return self.session.scalar(
            select(Subscriber)
            .where(Subscriber.id == subscriber_id, Subscriber.status == "active", Subscriber.confirmed_at.is_not(None))
            .with_for_update()
        )

    def _delivery(self, subscriber_id: int, digest_date: date) -> DigestDelivery | None:
        return self.session.scalar(select(DigestDelivery).where(
            DigestDelivery.subscriber_id == subscriber_id, DigestDelivery.digest_date == digest_date,
        ))

    def _latest(self, delivery_id: int) -> DigestDeliveryAttempt | None:
        return self.session.scalar(
            select(DigestDeliveryAttempt).where(DigestDeliveryAttempt.delivery_id == delivery_id)
            .order_by(DigestDeliveryAttempt.attempt_number.desc()).limit(1)
        )

    def latest_status(self, subscriber_id: int, digest_date: date) -> str | None:
        delivery = self._delivery(subscriber_id, digest_date)
        attempt = self._latest(delivery.id) if delivery else None
        return attempt.status if attempt else None

    def claim(self, subscriber_id: int, digest_date: date) -> tuple[DeliveryClaim | None, str]:
        if self.lock_active(subscriber_id) is None:
            return None, "inactive"
        delivery = self._delivery(subscriber_id, digest_date)
        if delivery is None:
            delivery = DigestDelivery(subscriber_id=subscriber_id, digest_date=digest_date)
            self.session.add(delivery)
            self.session.flush()
        previous = self._latest(delivery.id)
        if previous is not None and previous.status != "failed":
            return None, previous.status
        number = 1 if previous is None else previous.attempt_number + 1
        self.session.add(DigestDeliveryAttempt(delivery_id=delivery.id, attempt_number=number, status="sending"))
        return DeliveryClaim(delivery.id, number), "sending"

    def finish(self, claim: DeliveryClaim, outcome: Outcome) -> None:
        attempt = self.session.get(
            DigestDeliveryAttempt, (claim.delivery_id, claim.attempt_number), with_for_update=True,
        )
        if attempt is None or attempt.status != "sending":
            raise RuntimeError("Delivery claim is no longer open")
        attempt.status = outcome
        attempt.finished_at = datetime.now(timezone.utc)
