"""Deterministic detection of validating, cancelling, and pure courtesy messages.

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


_COURTESY_WORDS = set(
    """
    merci beaucoup mille fois bonne bon journee soiree fin de au revoir a bientot ok okay d
    accord daccord parfait super top genial cordialement bye salut thanks thank you c est note
    vous aussi egalement tres bien nickel excellent bcp mrc thx cimer docteur dr doc madame
    monsieur encore dcr dctr doct docteure doctoresse merciii stp svp
    """.split()
)
_COURTESY_CORE = set(
    "merci revoir bientot journee soiree thanks bye cordialement mrc thx cimer".split()
)


def _courtesy_word(word: str) -> str | None:
    """The word, or its form without a repeated last letter ("mercii" -> "merci"), if known."""
    for candidate in (word, re.sub(r"(.)\1+$", r"\1", word)):
        if candidate in _COURTESY_WORDS:
            return candidate
    return None


def is_courtesy(text: str) -> bool:
    """True for pure thanks / goodbye ("Merci beaucoup, bonne journée !") with no request.

    Answered by a fixed message: the model never gets a chance to re-quote a past order.
    """
    words = [_courtesy_word(w) for w in re.findall(r"[a-z]+", _fold(text))]
    return bool(words) and None not in words and bool(set(words) & _COURTESY_CORE)
