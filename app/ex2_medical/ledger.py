"""Delivery ledger: claim -> send -> mark sent (or release on failure).

The claim is an INSERT on a unique (patient, prescription hash) key, so two simultaneous lab
results from the same patient cannot both trigger a send.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime

from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError

from app.common.db import Database
from app.ex2_medical.models import SENDING, SENT, PrescriptionDelivery


@dataclass(frozen=True)
class AlreadyDelivered:
    sent_at: datetime | None  # None: another message is sending it right now


class DeliveryLedger:
    def __init__(self, db: Database) -> None:
        self.db = db

    def claim(
        self, patient_id: str, sha256: str, recipient: str, trigger_message_id: str
    ) -> int | AlreadyDelivered:
        """Returns a claim id to send, or AlreadyDelivered."""
        with self.db.session() as session:
            row = PrescriptionDelivery(
                patient_id=patient_id,
                prescription_sha256=sha256,
                recipient=recipient,
                status=SENDING,
                trigger_message_id=trigger_message_id,
            )
            session.add(row)
            try:
                session.commit()
                return row.id
            except IntegrityError:
                session.rollback()
            existing = session.scalar(
                select(PrescriptionDelivery).where(
                    PrescriptionDelivery.patient_id == patient_id,
                    PrescriptionDelivery.prescription_sha256 == sha256,
                )
            )
            return AlreadyDelivered(existing.sent_at if existing else None)

    def mark_sent(self, claim_id: int, provider_message_id: str) -> None:
        with self.db.session() as session, session.begin():
            row = session.get(PrescriptionDelivery, claim_id)
            row.status = SENT
            row.provider_message_id = provider_message_id
            row.sent_at = datetime.now(UTC)

    def release(self, claim_id: int) -> None:
        """The send failed: forget the claim so the next lab result can retry."""
        with self.db.session() as session, session.begin():
            session.execute(delete(PrescriptionDelivery).where(PrescriptionDelivery.id == claim_id))

    def deliveries(self, patient_id: str) -> list[PrescriptionDelivery]:
        with self.db.session() as session:
            return list(
                session.scalars(
                    select(PrescriptionDelivery)
                    .where(PrescriptionDelivery.patient_id == patient_id)
                    .order_by(PrescriptionDelivery.id)
                )
            )
