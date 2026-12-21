"""Ex2 table: every prescription sent, so the same one is never sent twice."""

from __future__ import annotations

from datetime import UTC, datetime

from sqlalchemy import DateTime, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.common.db import Base

SENDING, SENT = "sending", "sent"


def _now() -> datetime:
    return datetime.now(UTC)


class PrescriptionDelivery(Base):
    __tablename__ = "prescription_deliveries"
    __table_args__ = (
        # one delivery per patient AND per prescription version (a new PDF can be sent again)
        UniqueConstraint("patient_id", "prescription_sha256", name="one_delivery_per_version"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    patient_id: Mapped[str] = mapped_column(String(32))
    prescription_sha256: Mapped[str] = mapped_column(String(64))
    recipient: Mapped[str] = mapped_column(String(32))
    status: Mapped[str] = mapped_column(String(16), default=SENDING)
    trigger_message_id: Mapped[str] = mapped_column(String(255))  # the lab result that caused it
    provider_message_id: Mapped[str | None] = mapped_column(String(255))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
