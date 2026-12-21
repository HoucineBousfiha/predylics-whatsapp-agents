"""Voice notes -> text with faster-whisper, running locally (free, no API key, audio never leaves
the server).

WhatsApp voice notes are OGG/Opus. faster-whisper decodes them itself (PyAV), so no ffmpeg or
format conversion is needed. The model is downloaded once from Hugging Face, then cached.
"""

from __future__ import annotations

import asyncio
import io
import logging
import threading
import time
from collections.abc import Callable
from typing import Any

logger = logging.getLogger(__name__)

SAMPLE_RATE = 16_000
MAX_SECONDS = 120  # a site manager's order fits in 2 minutes; protects CPU time
# Vocabulary hint: helps Whisper spell the catalogue words correctly.
DOMAIN_PROMPT = (
    "Commande de matériaux chez PIOLET : plaques standard, plaques hydrofuges grand format, "
    "plaques hydrofuges compactes, mètres carrés, m², devis. Je valide le devis 2. Annuler."
)


class VoiceNoteTooLong(ValueError):
    pass


class WhisperTranscriber:
    def __init__(
        self,
        model_size: str = "small",
        language: str = "fr",
        model_factory: Callable[[], Any] | None = None,
    ) -> None:
        self.model_size = model_size
        self.language = language
        self._model_factory = model_factory or self._load_whisper
        self._model: Any = None
        self._lock = threading.Lock()

    def _load_whisper(self) -> Any:
        from faster_whisper import WhisperModel  # heavy import, only when voice is used

        return WhisperModel(self.model_size, device="cpu", compute_type="int8")

    def model(self) -> Any:
        """Load the model once (thread-safe); first call downloads it if needed."""
        with self._lock:
            if self._model is None:
                started = time.monotonic()
                self._model = self._model_factory()
                logger.info(
                    "whisper model %r ready in %.1fs", self.model_size, time.monotonic() - started
                )
            return self._model

    def warm_up(self) -> None:
        try:
            self.model()
        except Exception:
            logger.exception("whisper model %r could not be loaded", self.model_size)

    async def transcribe(self, audio: bytes, mime_type: str) -> str:
        # CPU-bound: run in a worker thread so the webhook keeps answering.
        return await asyncio.to_thread(self._transcribe_sync, audio, mime_type)

    def _transcribe_sync(self, audio: bytes, mime_type: str) -> str:
        from faster_whisper.audio import decode_audio

        samples = decode_audio(io.BytesIO(audio), sampling_rate=SAMPLE_RATE)
        seconds = len(samples) / SAMPLE_RATE
        if seconds > MAX_SECONDS:
            raise VoiceNoteTooLong(f"{seconds:.0f}s > {MAX_SECONDS}s")
        started = time.monotonic()
        segments, _info = self.model().transcribe(
            samples,
            language=self.language,
            beam_size=5,
            vad_filter=True,  # skip silences and background noise
            initial_prompt=DOMAIN_PROMPT,
            condition_on_previous_text=False,
        )
        text = " ".join(segment.text.strip() for segment in segments).strip()
        logger.info(
            "transcribed %.1fs of %s in %.1fs", seconds, mime_type, time.monotonic() - started
        )
        return text
