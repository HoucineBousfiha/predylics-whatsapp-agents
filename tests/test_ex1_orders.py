"""Exercise 1 business rules, starting with the exact scenario of the test."""

import threading
from decimal import Decimal

import pytest

from app.ex1_orders.messages import (
    cancel_message,
    confirmation_message,
    quote_message,
    render_error,
)
from app.ex1_orders.orders import (
    InsufficientStock,
    InvalidQuantity,
    LineRequest,
    QuoteCancelled,
    QuoteNotFound,
    QuoteReplaced,
    UnknownProduct,
)
from tests.ex1_helpers import make_service

CLIENT = "212600000001"
OTHER = "212600000002"

SPEC_DEVIS_2 = (
    "Devis 2 • Remplace le devis 1. Plaque hydrofuge grand format (HYD), 5 pièces à 14,80 € "
    "chacune. Total à payer 74,00 €. Pour commander, écrivez ou dites « Je valide le devis 2 ». "
    "Vous pouvez aussi modifier la demande ou répondre « Annuler »."
)


@pytest.fixture
def service(tmp_path):
    return make_service(tmp_path)


# ------------------------------------------------------------------ the test's scenario


def test_full_scenario_from_the_spec(service):
    # 1. "Il me faut sept mètres carrés de plaques standard"
    devis1 = service.create_quote(CLIENT, [LineRequest("STD", area_m2=Decimal("7"))])
    assert (devis1.number, devis1.replaces, devis1.total_cents) == (1, None, 2760)
    assert devis1.lines[0].quantity == 3  # ceil(7 / 3)
    assert quote_message(devis1) == (
        "Devis 1. Plaque standard (STD), 3 pièces à 9,20 € chacune (pour couvrir 7 m²). "
        "Total à payer 27,60 €. Pour commander, écrivez ou dites « Je valide le devis 1 ». "
        "Vous pouvez aussi modifier la demande ou répondre « Annuler »."
    )

    # 2. "Non, finalement cinq plaques hydrofuges grand format" -> devis 1 becomes void
    devis2 = service.create_quote(CLIENT, [LineRequest("HYD", pieces=5)])
    assert quote_message(devis2) == SPEC_DEVIS_2

    # validating the old quote is refused and points to the new one
    with pytest.raises(QuoteReplaced) as refused:
        service.confirm_quote(CLIENT, 1)
    assert render_error(refused.value) == (
        "Le devis 1 n'est plus valable : il a été remplacé par le devis 2. "
        "Pour commander, écrivez « Je valide le devis 2 »."
    )

    # 3. "Je valide le devis 2" -> reservation
    confirmation = service.confirm_quote(CLIENT, 2)
    assert confirmation_message(confirmation).startswith("Votre commande est confirmée !")
    assert service.stock_of("HYD") == 12 - 5
    assert service.stock_of("STD") == 40  # the void quote reserved nothing


# ------------------------------------------------------------------ idempotency & concurrency


def test_confirming_twice_reserves_once(service):
    service.create_quote(CLIENT, [LineRequest("HYD", pieces=5)])
    first = service.confirm_quote(CLIENT, 1)
    second = service.confirm_quote(CLIENT, 1)
    assert second.already_confirmed and second.order_id == first.order_id
    assert service.stock_of("HYD") == 7
    assert "déjà confirmé" in confirmation_message(second)


def test_concurrent_confirmations_reserve_once(service):
    service.create_quote(CLIENT, [LineRequest("HYD", pieces=5)])
    results, errors = [], []

    def confirm():
        try:
            results.append(service.confirm_quote(CLIENT, 1))
        except Exception as exc:  # pragma: no cover - would fail the test below
            errors.append(exc)

    threads = [threading.Thread(target=confirm) for _ in range(8)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert errors == []
    assert sum(not r.already_confirmed for r in results) == 1
    assert len({r.order_id for r in results}) == 1
    assert service.stock_of("HYD") == 7


# ------------------------------------------------------------------ stock


def test_quote_refused_when_stock_is_short_and_previous_quote_survives(service):
    service.create_quote(CLIENT, [LineRequest("STD", pieces=2)])
    with pytest.raises(InsufficientStock) as short:
        service.create_quote(CLIENT, [LineRequest("HYD", pieces=15)])
    assert (short.value.requested, short.value.available) == (15, 12)
    assert render_error(short.value) == (
        "Stock insuffisant pour Plaque hydrofuge grand format (HYD) : "
        "15 pièces demandées, 12 pièces disponibles."
    )
    assert service.active_quote(CLIENT).number == 1


def test_stock_rechecked_at_confirmation(service):
    service.create_quote(CLIENT, [LineRequest("HYD", pieces=10)])
    service.create_quote(OTHER, [LineRequest("HYD", pieces=5)])
    service.confirm_quote(OTHER, 1)  # 12 -> 7
    with pytest.raises(InsufficientStock) as short:
        service.confirm_quote(CLIENT, 1)
    assert short.value.available == 7
    assert service.active_quote(CLIENT).number == 1  # still active, can be re-quoted
    assert service.stock_of("HYD") == 7


def test_multi_line_reservation_is_all_or_nothing(service):
    service.create_quote(CLIENT, [LineRequest("STD", pieces=2), LineRequest("HYD", pieces=10)])
    service.create_quote(OTHER, [LineRequest("HYD", pieces=5)])
    service.confirm_quote(OTHER, 1)
    with pytest.raises(InsufficientStock):
        service.confirm_quote(CLIENT, 1)
    assert service.stock_of("STD") == 40  # STD line rolled back


def test_multi_line_quote_message(service):
    quote = service.create_quote(
        CLIENT, [LineRequest("STD", pieces=2), LineRequest("MINI", area_m2=Decimal("3"))]
    )
    assert quote.total_cents == 2 * 920 + 2 * 890
    text = quote_message(quote)
    assert "Plaque standard (STD), 2 pièces à 9,20 € chacune = 18,40 €." in text
    assert "(pour couvrir 3 m²) = 17,80 €." in text
    assert "Total à payer 36,20 €." in text


def test_seed_keeps_live_stock(service):
    service.create_quote(CLIENT, [LineRequest("HYD", pieces=5)])
    service.confirm_quote(CLIENT, 1)
    service.seed_stock()  # e.g. after a restart
    assert service.stock_of("HYD") == 7


# ------------------------------------------------------------------ quote lifecycle


def test_cancel(service):
    service.create_quote(CLIENT, [LineRequest("STD", pieces=1)])
    cancelled = service.cancel_active_quote(CLIENT)
    assert cancel_message(cancelled).startswith("Le devis 1 est annulé.")
    with pytest.raises(QuoteCancelled):
        service.confirm_quote(CLIENT, 1)
    assert service.cancel_active_quote(CLIENT) is None
    assert cancel_message(None).startswith("Vous n'avez aucun devis en cours")


def test_unknown_quote_number_points_to_active_one(service):
    service.create_quote(CLIENT, [LineRequest("STD", pieces=1)])
    with pytest.raises(QuoteNotFound) as missing:
        service.confirm_quote(CLIENT, 9)
    assert "devis en cours est le devis 1" in render_error(missing.value)


def test_quote_numbers_are_per_customer(service):
    assert service.create_quote(CLIENT, [LineRequest("STD", pieces=1)]).number == 1
    assert service.create_quote(OTHER, [LineRequest("STD", pieces=1)]).number == 1
    assert service.create_quote(CLIENT, [LineRequest("STD", pieces=1)]).number == 2


def test_new_quote_after_an_order_starts_fresh(service):
    service.create_quote(CLIENT, [LineRequest("STD", pieces=1)])
    service.confirm_quote(CLIENT, 1)
    quote = service.create_quote(CLIENT, [LineRequest("STD", pieces=1)])
    assert (quote.number, quote.replaces) == (2, None)


@pytest.mark.parametrize(
    ("request_", "error"),
    [
        (LineRequest("XYZ", pieces=1), UnknownProduct),
        (LineRequest("STD", pieces=0), InvalidQuantity),
        (LineRequest("STD", area_m2=Decimal("-2")), InvalidQuantity),
        (LineRequest("STD"), InvalidQuantity),
    ],
)
def test_invalid_requests(service, request_, error):
    with pytest.raises(error):
        service.create_quote(CLIENT, [request_])
    assert service.active_quote(CLIENT) is None


def test_refs_are_case_insensitive(service):
    assert service.create_quote(CLIENT, [LineRequest("hyd", pieces=1)]).lines[0].ref == "HYD"
