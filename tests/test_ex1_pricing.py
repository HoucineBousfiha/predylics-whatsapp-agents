from decimal import Decimal

import pytest

from app.ex1_orders.pricing import format_area, format_eur, pieces, plates_for_area, to_cents


@pytest.mark.parametrize(
    ("area", "surface", "plates"),
    [("7", "3", 3), ("6", "3", 2), ("6.01", "3", 3), ("0.5", "3", 1), ("7", "1.5", 5)],
)
def test_plates_are_rounded_up(area, surface, plates):
    assert plates_for_area(Decimal(area), Decimal(surface)) == plates


def test_area_must_be_positive():
    with pytest.raises(ValueError):
        plates_for_area(Decimal("0"), Decimal("3"))


def test_money_is_exact_in_cents():
    assert to_cents(Decimal("14.80")) == 1480
    assert to_cents(Decimal("8.90")) * 3 == 2670  # no float error
    assert format_eur(7400) == "74,00 €"
    assert format_eur(2760) == "27,60 €"
    assert format_eur(123450) == "1 234,50 €"
    assert format_eur(5) == "0,05 €"


def test_small_formatters():
    assert format_area(Decimal("7")) == "7"
    assert format_area(Decimal("7.50")) == "7,5"
    assert pieces(1) == "1 pièce" and pieces(5) == "5 pièces"
