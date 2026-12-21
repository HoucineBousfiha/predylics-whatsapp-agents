"""Idempotency: each incoming WhatsApp message is processed at most once.

Meta retries a webhook when it doesn't get a fast 200, and can deliver the same event twice.
The message id is the primary key, so the database itself guarantees a single winner,
even with concurrent requests.
"""

from __future__ import annotations

from datetime import UTC, datetime

from sqlalchemy import DateTime, String
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Mapped, mapped_column

from app.common.db import Base, Database


class ProcessedMessage(Base):
    __tablename__ = "processed_messages"

    message_id: Mapped[str] = mapped_column(String(255), primary_key=True)
    received_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(UTC)
    )


def claim_message(db: Database, message_id: str) -> bool:
    """True the first time a message id is seen, False for every duplicate."""
    with db.session() as session:
        session.add(ProcessedMessage(message_id=message_id))
        try:
            session.commit()
        except IntegrityError:
            session.rollback()
            return False
    return True
