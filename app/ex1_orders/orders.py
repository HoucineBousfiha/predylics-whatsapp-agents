"""PIOLET order logic: quotes, stock checks, confirmation and reservation.

Rules
- Quantities and prices are computed here, never by the LLM.
- One active quote per customer; a new quote replaces the previous one (devis 2 replaces devis 1).
- Only the active quote can be confirmed. Confirming twice is harmless (idempotent).
- Confirmation re-checks stock and reserves it atomically: all lines or nothing.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from decimal import Decimal

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from app.common.db import Database
from app.config import Catalog, Product
from app.ex1_orders.models import (
    ACTIVE,
    CANCELLED,
    CONFIRMED,
    REPLACED,
    Order,
    Quote,
    QuoteLine,
    Reservation,
    StockItem,
)
from app.ex1_orders.pricing import plates_for_area, to_cents

logger = logging.getLogger(__name__)


# --------------------------------------------------------------------------- inputs / outputs


@dataclass(frozen=True)
class LineRequest:
    """What the customer asked for: a number of pieces OR an area to cover."""

    ref: str
    pieces: int | None = None
    area_m2: Decimal | None = None


@dataclass(frozen=True)
class LineView:
    ref: str
    name: str
    quantity: int
    unit_price_cents: int
    line_total_cents: int
    area_m2: Decimal | None = None


@dataclass(frozen=True)
class QuoteView:
    number: int
    status: str
    replaces: int | None
    lines: tuple[LineView, ...]
    total_cents: int


@dataclass(frozen=True)
class Confirmation:
    order_id: int
    quote: QuoteView
    already_confirmed: bool


# --------------------------------------------------------------------------- errors


class OrderError(Exception):
    """A business rule refused the request; messages.render_error() explains it in French."""


class UnknownProduct(OrderError):
    def __init__(self, ref: str) -> None:
        super().__init__(ref)
        self.ref = ref


class InvalidQuantity(OrderError):
    def __init__(self, ref: str) -> None:
        super().__init__(ref)
        self.ref = ref


class InsufficientStock(OrderError):
    def __init__(self, ref: str, name: str, requested: int, available: int) -> None:
        super().__init__(f"{ref}: {requested} requested, {available} available")
        self.ref, self.name, self.requested, self.available = ref, name, requested, available


class QuoteNotFound(OrderError):
    def __init__(self, number: int | None, active: int | None) -> None:
        super().__init__(number)
        self.number, self.active = number, active


class QuoteReplaced(OrderError):
    def __init__(self, number: int, active: int | None) -> None:
        super().__init__(number)
        self.number, self.active = number, active


class QuoteCancelled(OrderError):
    def __init__(self, number: int) -> None:
        super().__init__(number)
        self.number = number


# --------------------------------------------------------------------------- service


class OrderService:
    def __init__(self, db: Database, catalog: Catalog) -> None:
        self.db = db
        self.products: dict[str, Product] = {p.ref: p for p in catalog.products}

    # ---- catalogue & stock

    def seed_stock(self) -> None:
        """Create stock rows from catalog.yaml for new products. Existing stock is kept
        (it is live data: reservations decrement it). Delete local.db to start over."""
        with self.db.session() as session, session.begin():
            existing = set(session.scalars(select(StockItem.ref)))
            for product in self.products.values():
                if product.ref not in existing:
                    session.add(StockItem(ref=product.ref, quantity=product.stock))

    def stock_of(self, ref: str) -> int:
        with self.db.session() as session:
            return session.scalar(select(StockItem.quantity).where(StockItem.ref == ref)) or 0

    def price_line(self, request: LineRequest) -> LineView:
        product = self.products.get(request.ref.upper())
        if product is None:
            raise UnknownProduct(request.ref)
        if request.pieces is not None:
            if request.pieces <= 0:
                raise InvalidQuantity(product.ref)
            quantity, area = request.pieces, None
        elif request.area_m2 is not None:
            if request.area_m2 <= 0:
                raise InvalidQuantity(product.ref)
            quantity, area = plates_for_area(request.area_m2, product.surface_m2), request.area_m2
        else:
            raise InvalidQuantity(product.ref)
        unit = to_cents(product.unit_price)
        return LineView(product.ref, product.name, quantity, unit, unit * quantity, area)

    # ---- quotes

    def create_quote(self, customer: str, requests: list[LineRequest]) -> QuoteView:
        """Price the request, check stock, and make it the customer's only active quote."""
        if not requests:
            raise InvalidQuantity("")
        lines = [self.price_line(r) for r in requests]
        with self.db.session() as session, session.begin():
            for line in lines:
                available = self._stock(session, line.ref)
                if line.quantity > available:
                    raise InsufficientStock(line.ref, line.name, line.quantity, available)
            previous = self._active(session, customer)
            if previous is not None:
                previous.status = REPLACED
            last = session.scalar(select(func.max(Quote.number)).where(Quote.customer == customer))
            quote = Quote(
                customer=customer,
                number=(last or 0) + 1,
                status=ACTIVE,
                replaces=previous.number if previous else None,
                total_cents=sum(line.line_total_cents for line in lines),
                lines=[
                    QuoteLine(
                        ref=line.ref,
                        name=line.name,
                        quantity=line.quantity,
                        unit_price_cents=line.unit_price_cents,
                        line_total_cents=line.line_total_cents,
                        area_m2=str(line.area_m2) if line.area_m2 is not None else None,
                    )
                    for line in lines
                ],
            )
            session.add(quote)
            session.flush()
            logger.info(
                "quote %s #%s created (replaces %s)", customer, quote.number, quote.replaces
            )
            return _view(quote)

    def active_quote(self, customer: str) -> QuoteView | None:
        with self.db.session() as session:
            quote = self._active(session, customer)
            return _view(quote) if quote else None

    def cancel_active_quote(self, customer: str) -> QuoteView | None:
        with self.db.session() as session, session.begin():
            quote = self._active(session, customer)
            if quote is None:
                return None
            quote.status = CANCELLED
            return _view(quote)

    # ---- confirmation

    def confirm_quote(self, customer: str, number: int) -> Confirmation:
        """Confirm quote `number` and reserve its stock — all lines or nothing.

        Idempotent: confirming an already confirmed quote returns the existing order.
        Safe under concurrency: the stock decrement is a conditional UPDATE
        (`quantity >= needed`) and `orders.quote_id` is unique.
        """
        with self.db.session() as session, session.begin():
            quote = session.scalar(
                select(Quote).where(Quote.customer == customer, Quote.number == number)
            )
            if quote is None:
                active = self._active(session, customer)
                raise QuoteNotFound(number, active.number if active else None)
            if quote.status == CONFIRMED:
                order = session.scalar(select(Order).where(Order.quote_id == quote.id))
                return Confirmation(order.id, _view(quote), already_confirmed=True)
            if quote.status == REPLACED:
                active = self._active(session, customer)
                raise QuoteReplaced(number, active.number if active else None)
            if quote.status == CANCELLED:
                raise QuoteCancelled(number)

            for line in quote.lines:
                result = session.execute(
                    update(StockItem)
                    .where(StockItem.ref == line.ref, StockItem.quantity >= line.quantity)
                    .values(quantity=StockItem.quantity - line.quantity)
                )
                if result.rowcount != 1:  # someone else took the stock since the quote
                    raise InsufficientStock(
                        line.ref, line.name, line.quantity, self._stock(session, line.ref)
                    )  # leaving the `begin()` block with an error rolls everything back
            quote.status = CONFIRMED
            order = Order(
                quote_id=quote.id,
                customer=customer,
                total_cents=quote.total_cents,
                reservations=[Reservation(ref=x.ref, quantity=x.quantity) for x in quote.lines],
            )
            session.add(order)
            session.flush()
            logger.info("order %s confirmed: quote %s #%s", order.id, customer, number)
            return Confirmation(order.id, _view(quote), already_confirmed=False)

    # ---- helpers

    @staticmethod
    def _active(session: Session, customer: str) -> Quote | None:
        return session.scalar(
            select(Quote).where(Quote.customer == customer, Quote.status == ACTIVE)
        )

    @staticmethod
    def _stock(session: Session, ref: str) -> int:
        return session.scalar(select(StockItem.quantity).where(StockItem.ref == ref)) or 0


def _view(quote: Quote) -> QuoteView:
    return QuoteView(
        number=quote.number,
        status=quote.status,
        replaces=quote.replaces,
        lines=tuple(
            LineView(
                ref=line.ref,
                name=line.name,
                quantity=line.quantity,
                unit_price_cents=line.unit_price_cents,
                line_total_cents=line.line_total_cents,
                area_m2=Decimal(line.area_m2) if line.area_m2 else None,
            )
            for line in quote.lines
        ),
        total_cents=quote.total_cents,
    )
