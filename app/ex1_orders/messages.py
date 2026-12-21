"""French WhatsApp messages. Quote and confirmation texts always come from here, never from
free LLM output, so amounts and wording are exactly right."""

from __future__ import annotations

from app.ex1_orders.orders import (
    Confirmation,
    InsufficientStock,
    InvalidQuantity,
    OrderError,
    QuoteCancelled,
    QuoteNotFound,
    QuoteReplaced,
    QuoteView,
    UnknownProduct,
)
from app.ex1_orders.pricing import format_area, format_eur, pieces


def quote_message(quote: QuoteView) -> str:
    """Matches the test's example:
    Devis 2 • Remplace le devis 1. Plaque hydrofuge grand format (HYD), 5 pièces à 14,80 €
    chacune. Total à payer 74,00 €. Pour commander, écrivez ou dites « Je valide le devis 2 ».
    Vous pouvez aussi modifier la demande ou répondre « Annuler »."""
    header = f"Devis {quote.number}"
    header += f" • Remplace le devis {quote.replaces}." if quote.replaces else "."
    lines = []
    for line in quote.lines:
        text = (
            f"{line.name} ({line.ref}), {pieces(line.quantity)} à "
            f"{format_eur(line.unit_price_cents)} chacune"
        )
        if line.area_m2 is not None:
            text += f" (pour couvrir {format_area(line.area_m2)} m²)"
        if len(quote.lines) > 1:
            text += f" = {format_eur(line.line_total_cents)}"
        lines.append(text + ".")
    return " ".join(
        [
            header,
            *lines,
            f"Total à payer {format_eur(quote.total_cents)}.",
            f"Pour commander, écrivez ou dites « Je valide le devis {quote.number} ».",
            "Vous pouvez aussi modifier la demande ou répondre « Annuler ».",
        ]
    )


def confirmation_message(confirmation: Confirmation) -> str:
    quote = confirmation.quote
    if confirmation.already_confirmed:
        return (
            f"Le devis {quote.number} est déjà confirmé (commande n° {confirmation.order_id}). "
            "Rien n'a été réservé une seconde fois."
        )
    return (
        "Votre commande est confirmée !\n"
        f"Commande n° {confirmation.order_id} — devis {quote.number}, "
        f"total {format_eur(quote.total_cents)}. Le matériel est réservé pour vous."
    )


def cancel_message(quote: QuoteView | None) -> str:
    if quote is None:
        return "Vous n'avez aucun devis en cours. Dites-moi ce dont vous avez besoin."
    return f"Le devis {quote.number} est annulé. Dites-moi si vous souhaitez une nouvelle demande."


def render_error(error: OrderError) -> str:
    match error:
        case InsufficientStock():
            if error.available == 0:
                return f"{error.name} ({error.ref}) est en rupture de stock."
            return (
                f"Stock insuffisant pour {error.name} ({error.ref}) : "
                f"{pieces(error.requested)} demandées, {pieces(error.available)} disponibles."
            )
        case QuoteReplaced():
            follow = (
                f" Pour commander, écrivez « Je valide le devis {error.active} »."
                if error.active
                else ""
            )
            return (
                f"Le devis {error.number} n'est plus valable : il a été remplacé"
                + (f" par le devis {error.active}." if error.active else ".")
                + follow
            )
        case QuoteCancelled():
            return f"Le devis {error.number} a été annulé et ne peut plus être validé."
        case QuoteNotFound():
            if error.active:
                return (
                    f"Je ne trouve pas de devis {error.number}. Votre devis en cours est le "
                    f"devis {error.active} : écrivez « Je valide le devis {error.active} »."
                )
            return "Vous n'avez aucun devis en cours à valider."
        case UnknownProduct():
            return f"Je ne connais pas le produit « {error.ref} » dans notre catalogue."
        case InvalidQuantity():
            return "Pouvez-vous préciser la quantité (en pièces ou en m²) ?"
    return "Désolé, je n'ai pas pu traiter cette demande."


COURTESY = "Merci à vous, bonne journée ! N'hésitez pas à nous écrire pour une prochaine commande."
