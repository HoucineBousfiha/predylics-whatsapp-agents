import asyncio
import threading
from types import SimpleNamespace

import pytest

from app.ex1_orders import transcribe
from app.ex1_orders.transcribe import VoiceNoteTooLong, WhisperTranscriber
from tests.conftest import FIXTURES

VOICE_NOTE = (FIXTURES / "voice_note_tone.ogg").read_bytes()  # OGG/Opus mono, 1.5 s


class FakeWhisper:
    def __init__(self, words=("Il me faut", "sept mètres carrés")):
        self.words = words
        self.calls = []

    def transcribe(self, samples, **options):
        self.calls.append((samples, options))
        return (SimpleNamespace(text=f" {w} ") for w in self.words), SimpleNamespace()


def make(fake=None):
    fake = fake or FakeWhisper()
    return WhisperTranscriber("small", model_factory=lambda: fake), fake


def test_whatsapp_ogg_opus_is_decoded_without_ffmpeg():
    transcriber, fake = make()
    text = asyncio.run(transcriber.transcribe(VOICE_NOTE, "audio/ogg; codecs=opus"))
    assert text == "Il me faut sept mètres carrés"
    samples, options = fake.calls[0]
    assert abs(len(samples) - 1.5 * 16_000) < 1_600  # 1.5 s at 16 kHz
    assert options["language"] == "fr"
    assert options["vad_filter"] is True
    assert "hydrofuges" in options["initial_prompt"]


def test_long_voice_notes_are_refused(monkeypatch):
    monkeypatch.setattr(transcribe, "MAX_SECONDS", 1)
    transcriber, fake = make()
    with pytest.raises(VoiceNoteTooLong):
        asyncio.run(transcriber.transcribe(VOICE_NOTE, "audio/ogg"))
    assert fake.calls == []  # the model is not even called


def test_model_is_loaded_once_even_concurrently():
    loads = []

    def factory():
        loads.append(1)
        return FakeWhisper()

    transcriber = WhisperTranscriber("small", model_factory=factory)
    threads = [threading.Thread(target=transcriber.warm_up) for _ in range(5)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    asyncio.run(transcriber.transcribe(VOICE_NOTE, "audio/ogg"))
    assert len(loads) == 1


def test_warm_up_failure_is_logged_not_raised():
    def broken():
        raise RuntimeError("no network")

    WhisperTranscriber("small", model_factory=broken).warm_up()  # must not raise
