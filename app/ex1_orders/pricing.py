"""Pure money and quantity functions. Amounts are integer cents: no float rounding errors."""

from __future__ import annotations

from decimal import ROUND_CEILING, ROUND_HALF_UP, Decimal


def to_cents(amount: Decimal) -> int:
    return int((amount * 100).quantize(Decimal(1), rounding=ROUND_HALF_UP))


def plates_for_area(area_m2: Decimal, surface_m2: Decimal) -> int:
    """Plates needed to cover an area: always rounded UP (7 m² / 3 m² -> 3 plates)."""
    if area_m2 <= 0:
        raise ValueError("area must be positive")
    if surface_m2 <= 0:
        raise ValueError("plate surface must be positive")
    return int((area_m2 / surface_m2).to_integral_value(rounding=ROUND_CEILING))


def format_eur(cents: int) -> str:
    """French format: 7400 -> '74,00 €', 123450 -> '1 234,50 €'."""
    sign = "-" if cents < 0 else ""
    euros, rest = divmod(abs(cents), 100)
    return f"{sign}{euros:,}".replace(",", " ") + f",{rest:02d} €"


def format_area(area_m2: Decimal) -> str:
    """7 -> '7', 7.50 -> '7,5'."""
    text = f"{area_m2.normalize():f}"
    return text.replace(".", ",")


def pieces(quantity: int) -> str:
    return f"{quantity} pièce" if quantity == 1 else f"{quantity} pièces"
