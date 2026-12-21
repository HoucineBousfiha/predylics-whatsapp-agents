import pytest

from app.ex1_orders.intents import is_cancel, is_courtesy, parse_validation


@pytest.mark.parametrize(
    ("text", "number"),
    [
        ("Je valide le devis 2", 2),
        ("je VALIDE devis 3", 3),
        ("Validé, devis numéro 4", 4),
        ("je valide le devis n°2", 2),
        ("OK je valide le devis 12 merci", 12),
        ("je ne valide pas le devis 2", None),
        ("Je valide pas le devis 2", None),
        ("Il me faut sept mètres carrés de plaques standard", None),
        ("devis 2", None),
    ],
)
def test_parse_validation(text, number):
    assert parse_validation(text) == number


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("Annuler", True),
        ("annule", True),
        ("J'annule la commande", True),
        ("je annule", True),
        ("Bonjour", False),
        ("je ne veux pas annuler", False),
    ],
)
def test_is_cancel(text, expected):
    assert is_cancel(text) is expected


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("Merci beaucoup, bonne journée !", True),
        ("merci", True),
        ("Super, merci, au revoir", True),
        ("Ok merci à bientôt 🙂", True),
        ("Mercii", True),
        ("Merci bcp", True),
        ("Merci docteur !", True),
        ("Merci bcp dcr", True),
        ("Parfait", False),  # no thanks/goodbye word: left to the model
        ("Merci, il me faut aussi 3 plaques standard", False),
        ("Merci, et 5 plaques hydrofuges grand format", False),
        ("Parfait, je valide le devis 2 !", False),
        ("", False),
    ],
)
def test_is_courtesy(text, expected):
    assert is_courtesy(text) is expected
