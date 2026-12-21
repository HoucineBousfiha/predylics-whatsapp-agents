"""The Ex1 assistant with a scripted Claude: checks the plumbing, not the model's wording."""

import asyncio
import json

import pytest

from app.common.db import Database
from app.config import get_settings, load_catalog
from app.ex1_orders.agent import MAX_TOOL_ROUNDS, OrderAgent
from app.ex1_orders.conversation import ConversationStore
from app.ex1_orders.handler import (
    AI_DISABLED,
    CLARIFY,
    TECHNICAL_ERROR,
    VOICE_UNAVAILABLE,
    Ex1Assistant,
)
from app.ex1_orders.messages import COURTESY
from app.ex1_orders.orders import OrderService
from app.whatsapp.models import IncomingMessage, MessageType
from tests.fake_llm import FakeLLM, text, tool

CLIENT = "212600000001"
SPEC_DEVIS_2 = (
    "Devis 2 • Remplace le devis 1. Plaque hydrofuge grand format (HYD), 5 pièces à 14,80 € "
    "chacune. Total à payer 74,00 €. Pour commander, écrivez ou dites « Je valide le devis 2 ». "
    "Vous pouvez aussi modifier la demande ou répondre « Annuler »."
)


@pytest.fixture
def setup(tmp_path):
    db = Database(f"sqlite:///{tmp_path}/agent.db")
    db.create_all()
    orders = OrderService(db, load_catalog(get_settings()))
    orders.seed_stock()
    return orders, ConversationStore(db)


def assistant(setup, *script):
    orders, conversations = setup
    llm = FakeLLM(*script)
    agent = OrderAgent(llm, "fake-model", orders)
    return Ex1Assistant(orders, conversations, agent), llm, orders


def say(bot, message):
    return asyncio.run(bot.respond(CLIENT, message))


def test_spec_scenario_end_to_end(setup):
    bot, llm, orders = assistant(
        setup,
        tool("create_quote", lines=[{"ref": "STD", "area_m2": 7}]),
        text(""),
        tool("create_quote", lines=[{"ref": "HYD", "pieces": 5}]),
        text("Voici votre nouveau devis."),  # ignored: the quote template is sent instead
    )
    first = say(bot, "Il me faut sept mètres carrés de plaques standard")
    assert first.startswith("Devis 1. Plaque standard (STD), 3 pièces à 9,20 € chacune")
    assert say(bot, "Non, finalement cinq plaques hydrofuges grand format") == SPEC_DEVIS_2

    calls_before = len(llm.calls)
    confirmation = say(bot, "Je valide le devis 2")
    assert confirmation.startswith("Votre commande est confirmée !")
    assert len(llm.calls) == calls_before  # validation never goes through the LLM
    assert orders.stock_of("HYD") == 7


def test_thanks_after_confirmation_never_creates_a_new_quote(setup):
    """Real bug seen in the demo: "Merci" after the confirmation made the model quote again."""
    bot, llm, orders = assistant(
        setup,
        tool("create_quote", lines=[{"ref": "HYD", "pieces": 5}]),
        text(""),
        tool("create_quote", lines=[{"ref": "HYD", "pieces": 5}]),  # must never be used
    )
    say(bot, "5 plaques hydrofuges grand format")
    assert say(bot, "Parfait, je valide le devis 1 !").startswith("Votre commande est confirmée !")
    calls = len(llm.calls)
    assert say(bot, "Merci beaucoup, bonne journée !") == COURTESY
    assert len(llm.calls) == calls  # answered by the code, not the model
    assert orders.active_quote(CLIENT) is None


def test_ambiguous_request_gets_a_question_and_no_quote(setup):
    question = "Grand format (HYD, 3 m²) ou compacte (MINI, 1,5 m²) ?"
    bot, _, orders = assistant(setup, text(question))
    assert say(bot, "Il me faut 4 plaques hydrofuges") == question
    assert orders.active_quote(CLIENT) is None


def test_history_and_active_quote_are_given_to_the_model(setup):
    bot, llm, _ = assistant(
        setup,
        tool("create_quote", lines=[{"ref": "STD", "pieces": 2}]),
        text(""),
        text("D'accord."),
    )
    say(bot, "2 plaques standard")
    say(bot, "La livraison est possible demain ?")
    last = llm.calls[-1]
    assert [m["role"] for m in last["messages"]] == ["user", "assistant", "user"]
    assert last["messages"][1]["content"].startswith("Devis 1.")
    assert "Devis en cours : devis 1 (STD × 2 pièces" in last["system"]
    assert "STD : Plaque standard, couvre 3 m², 9,20 €" in last["system"]
    assert {t["name"] for t in last["tools"]} >= {"create_quote", "compute_quantity"}
    assert "confirm" not in json.dumps([t["name"] for t in last["tools"]])


def test_stock_error_is_reported_to_the_model(setup):
    bot, llm, orders = assistant(
        setup,
        tool("create_quote", lines=[{"ref": "HYD", "pieces": 15}]),
        text("Il ne reste que 12 plaques HYD. Je vous en réserve 12 ?"),
    )
    reply = say(bot, "15 plaques hydrofuges grand format")
    [result] = llm.tool_results(1)
    assert result["is_error"] is True
    assert "12 pièces disponibles" in result["content"]
    assert reply.startswith("Il ne reste que 12")
    assert orders.active_quote(CLIENT) is None


def test_compute_quantity_tool_does_not_create_a_quote(setup):
    bot, llm, orders = assistant(
        setup,
        tool("compute_quantity", ref="MINI", area_m2=7),
        text("Il faut 5 plaques MINI, soit 44,50 €."),
    )
    say(bot, "Combien de plaques compactes pour 7 m² ?")
    [result] = llm.tool_results(1)
    assert json.loads(result["content"]) == {
        "ref": "MINI",
        "plates": 5,
        "total": "44,50 €",
        "stock_available": 20,
        "enough_stock": True,
    }
    assert orders.active_quote(CLIENT) is None


def test_bad_tool_arguments_are_returned_as_errors(setup):
    bot, llm, _ = assistant(
        setup,
        tool("create_quote", lines=[{"ref": "STD", "pieces": 2, "area_m2": 6}]),
        tool("no_such_tool"),
        text("Pouvez-vous préciser ?"),
    )
    say(bot, "des plaques")
    assert (
        llm.tool_results(1)[0]["is_error"]
        and "pieces, soit area_m2" in llm.tool_results(1)[0]["content"]
    )
    assert "outil inconnu" in llm.tool_results(2)[0]["content"]


def test_cancel_is_handled_without_the_model(setup):
    bot, llm, _ = assistant(
        setup, tool("create_quote", lines=[{"ref": "STD", "pieces": 1}]), text("")
    )
    say(bot, "1 plaque standard")
    assert say(bot, "Annuler").startswith("Le devis 1 est annulé.")
    assert len(llm.calls) == 2


def test_empty_model_answer_falls_back_to_a_question(setup):
    bot, _, _ = assistant(setup, text(""))
    assert say(bot, "euh") == CLARIFY


def test_api_failure_gives_a_polite_message(setup):
    bot, llm, _ = assistant(setup)  # empty script -> the fake raises
    assert say(bot, "Bonjour") == TECHNICAL_ERROR


def test_tool_loop_is_bounded(setup):
    script = [tool("get_catalog") for _ in range(MAX_TOOL_ROUNDS)]
    bot, llm, _ = assistant(setup, *script)
    assert say(bot, "boucle") == CLARIFY
    assert len(llm.calls) == MAX_TOOL_ROUNDS


def test_without_api_key_only_deterministic_actions_work(setup):
    orders, conversations = setup
    bot = Ex1Assistant(orders, conversations, agent=None)
    assert say(bot, "Bonjour") == AI_DISABLED
    assert say(bot, "Je valide le devis 1") == "Vous n'avez aucun devis en cours à valider."


class _Provider:
    def __init__(self):
        self.sent = []

    async def send_text(self, business_id, to, body):
        self.sent.append(body)

    async def download_media(self, media_id):
        return b"OGG", "audio/ogg"


class _Transcriber:
    async def transcribe(self, audio, mime_type):
        assert audio == b"OGG"
        return "Il me faut sept mètres carrés de plaques standard"


def _voice() -> IncomingMessage:
    return IncomingMessage("m1", "B", CLIENT, MessageType.AUDIO, media_id="M1")


def test_voice_note_without_transcriber(setup):
    bot, _, _ = assistant(setup)
    provider = _Provider()
    asyncio.run(bot.handle_message(_voice(), provider))
    assert provider.sent == [VOICE_UNAVAILABLE]


def test_voice_note_is_transcribed_then_handled_like_text(setup):
    bot, _, _ = assistant(
        setup, tool("create_quote", lines=[{"ref": "STD", "area_m2": 7}]), text("")
    )
    bot.transcriber = _Transcriber()
    provider = _Provider()
    asyncio.run(bot.handle_message(_voice(), provider))
    [reply] = provider.sent
    understood, answer = reply.split("\n\n", 1)
    assert understood == "🎙️ J'ai compris : « Il me faut sept mètres carrés de plaques standard »"
    assert answer.startswith("Devis 1. Plaque standard (STD), 3 pièces")


class _BrokenTranscriber:
    async def transcribe(self, audio, mime_type):
        raise RuntimeError("decoder crashed")


def test_voice_note_transcription_error_asks_to_write(setup):
    bot, _, _ = assistant(setup)
    bot.transcriber = _BrokenTranscriber()
    provider = _Provider()
    asyncio.run(bot.handle_message(_voice(), provider))
    assert provider.sent == [VOICE_UNAVAILABLE]
