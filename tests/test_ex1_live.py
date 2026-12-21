"""Real Claude, real prompt: run on demand (costs ~0.01 $ with Haiku).

uv run pytest -m live            # uses ANTHROPIC_API_KEY and LLM_MODEL from .env
"""

import asyncio
import os

import pytest
from anthropic import AsyncAnthropic
from dotenv import dotenv_values

from app.config import BASE_DIR
from app.ex1_orders.agent import OrderAgent
from app.ex1_orders.conversation import ConversationStore
from app.ex1_orders.handler import TECHNICAL_ERROR, Ex1Assistant
from app.ex1_orders.messages import quote_message
from tests.ex1_helpers import make_service

pytestmark = pytest.mark.live
CLIENT = "212600000001"


def _env(name: str, default: str = "") -> str:
    return os.environ.get(name) or dotenv_values(BASE_DIR / ".env").get(name) or default


@pytest.fixture
def live(tmp_path):
    key = _env("ANTHROPIC_API_KEY")
    if not key:
        pytest.skip("ANTHROPIC_API_KEY not set")
    orders = make_service(tmp_path)
    model = _env("LLM_MODEL", "claude-haiku-5-5")
    return orders, ConversationStore(orders.db), key, model


async def _conversation(live, messages):
    orders, conversations, key, model = live
    async with AsyncAnthropic(api_key=key) as client:
        bot = Ex1Assistant(orders, conversations, OrderAgent(client, model, orders))
        replies = []
        for message in messages:
            replies.append(await bot.respond(CLIENT, message))
            print(f"\nclient > {message}\nbot    > {replies[-1]}")
            assert replies[-1] != TECHNICAL_ERROR, "Claude API call failed: see the log above"
        return replies


def test_live_spec_scenario(live):
    orders = live[0]
    replies = asyncio.run(
        _conversation(
            live,
            [
                "Il me faut sept mètres carrés de plaques standard",
                "Non, finalement cinq plaques hydrofuges grand format",
                "Je valide le devis 2",
            ],
        )
    )
    assert replies[0].startswith("Devis 1. Plaque standard (STD), 3 pièces")
    devis2 = orders.active_quote(CLIENT)
    assert devis2 is None  # confirmed
    assert replies[1] == quote_message(_quote(orders, 2))
    assert replies[2].startswith("Votre commande est confirmée !")
    assert orders.stock_of("HYD") == 7


def test_live_ambiguity_triggers_a_question(live):
    orders = live[0]
    [reply] = asyncio.run(_conversation(live, ["Bonjour, il me faut 4 plaques hydrofuges"]))
    assert orders.active_quote(CLIENT) is None
    assert "?" in reply


def _quote(orders, number):
    from sqlalchemy import select

    from app.ex1_orders.models import Quote
    from app.ex1_orders.orders import _view

    with orders.db.session() as session:
        return _view(
            session.scalar(select(Quote).where(Quote.customer == CLIENT, Quote.number == number))
        )


VOICE_DIR = BASE_DIR / "samples" / "voice"


def test_live_voice_note_transcription():
    """Record yourself saying "Il me faut sept mètres carrés de plaques standard" and save it
    in samples/voice/ (WhatsApp .ogg, iPhone/Mac .m4a, .mp3 or .wav). First run downloads the
    Whisper model (~480 MB for "small")."""
    from app.ex1_orders.transcribe import WhisperTranscriber

    recordings = sorted(
        p for p in VOICE_DIR.glob("*") if p.suffix in {".ogg", ".m4a", ".mp3", ".wav"}
    )
    if not recordings:
        pytest.skip("no recording in samples/voice/")
    transcriber = WhisperTranscriber(_env("WHISPER_MODEL", "small") or "small")
    for path in recordings:
        text = asyncio.run(transcriber.transcribe(path.read_bytes(), path.suffix))
        print(f"\n{path.name} -> {text!r}")
        assert text.strip(), f"empty transcription for {path.name}"
