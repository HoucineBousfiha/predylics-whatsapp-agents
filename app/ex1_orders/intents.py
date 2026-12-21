"""Deterministic detection of the two actions that change state: validating and cancelling.

The LLM proposes, but stock is only reserved when the customer's own words match an explicit
"je valide le devis N". This is a guardrail against the model confirming on its own.
"""

from __future__ import annotations

import re
import unicodedata

_NEGATION = re.compile(r"\b(?:ne|n|pas|jamais|plus)\b")
_VALIDATE = re.compile(r"\bvalid\w*\b.*?\bdevis\s*(?:n(?:umero|o)?\s*[.°]?\s*|[°#]\s*)?(\d+)")
_CANCEL = re.compile(r"^\W*(?:je\s+|j\W?\s*)?annul\w*\b")


def _fold(text: str) -> str:
    """Lowercase without accents: 'Validé' -> 'valide'."""
    decomposed = unicodedata.normalize("NFKD", text.lower())
    return "".join(c for c in decomposed if not unicodedata.combining(c))


def parse_validation(text: str) -> int | None:
    """Quote number in "je valide le devis 2" (any accents/case), else None. Negations -> None."""
    folded = _fold(text)
    match = _VALIDATE.search(folded)
    if not match:
        return None
    before_number = folded[: folded.rfind("devis", 0, match.start(1))]  # ignore "n°" etc.
    if _NEGATION.search(before_number):
        return None
    return int(match.group(1))


def is_cancel(text: str) -> bool:
    """True for "Annuler", "annule", "j'annule la commande"... at the start of the message."""
    return bool(_CANCEL.search(_fold(text)))
