"""Ex1 tables. Product data (name, price, surface) lives in config/catalog.yaml;
the database holds what changes at runtime: stock, quotes, orders, reservations."""

from __future__ import annotations

from datetime import UTC, datetime

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.common.db import Base

ACTIVE, REPLACED, CANCELLED, CONFIRMED = "active", "replaced", "cancelled", "confirmed"


def _now() -> datetime:
    return datetime.now(UTC)


class StockItem(Base):
    __tablename__ = "stock"
    __table_args__ = (CheckConstraint("quantity >= 0", name="stock_not_negative"),)

    ref: Mapped[str] = mapped_column(String(32), primary_key=True)
    quantity: Mapped[int]


class Quote(Base):
    __tablename__ = "quotes"
    __table_args__ = (UniqueConstraint("customer", "number", name="one_number_per_customer"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    customer: Mapped[str] = mapped_column(String(32), index=True)  # WhatsApp number
    number: Mapped[int]  # 1, 2, 3... per customer
    status: Mapped[str] = mapped_column(String(16), default=ACTIVE)
    replaces: Mapped[int | None]  # number of the quote it replaced
    total_cents: Mapped[int]
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)
    lines: Mapped[list[QuoteLine]] = relationship(
        cascade="all, delete-orphan", order_by="QuoteLine.id", lazy="selectin"
    )


class QuoteLine(Base):
    __tablename__ = "quote_lines"

    id: Mapped[int] = mapped_column(primary_key=True)
    quote_id: Mapped[int] = mapped_column(ForeignKey("quotes.id"))
    ref: Mapped[str] = mapped_column(String(32))
    name: Mapped[str] = mapped_column(String(200))  # snapshot: the quote never changes
    quantity: Mapped[int]
    unit_price_cents: Mapped[int]
    line_total_cents: Mapped[int]
    area_m2: Mapped[str | None] = mapped_column(String(16))  # requested area, exact decimal text


class Order(Base):
    __tablename__ = "orders"

    id: Mapped[int] = mapped_column(primary_key=True)
    quote_id: Mapped[int] = mapped_column(ForeignKey("quotes.id"), unique=True)  # one order max
    customer: Mapped[str] = mapped_column(String(32), index=True)
    total_cents: Mapped[int]
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)
    reservations: Mapped[list[Reservation]] = relationship(
        cascade="all, delete-orphan", lazy="selectin"
    )


class Reservation(Base):
    __tablename__ = "reservations"

    id: Mapped[int] = mapped_column(primary_key=True)
    order_id: Mapped[int] = mapped_column(ForeignKey("orders.id"))
    ref: Mapped[str] = mapped_column(String(32))
    quantity: Mapped[int]


class ConversationMessage(Base):
    """WhatsApp history per customer, so the agent understands "non, finalement…"."""

    __tablename__ = "conversation_messages"

    id: Mapped[int] = mapped_column(primary_key=True)
    customer: Mapped[str] = mapped_column(String(32), index=True)
    role: Mapped[str] = mapped_column(String(16))  # user | assistant
    content: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)
