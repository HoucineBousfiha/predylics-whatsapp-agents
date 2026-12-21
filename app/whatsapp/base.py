"""The interface every WhatsApp provider implements (Meta Cloud API, Twilio, console)."""

from __future__ import annotations

import json
from abc import ABC, abstractmethod
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from fastapi import Response
from fastapi.responses import JSONResponse

from app.whatsapp.models import DeliveryStatus, IncomingMessage


class WhatsAppError(RuntimeError):
    """The provider refused or failed a request."""


class WhatsAppProvider(ABC):
    name: str

    def decode_body(self, raw_body: bytes) -> dict[str, Any]:
        """Webhook body -> dict (JSON by default; Twilio sends a form)."""
        return json.loads(raw_body)

    @abstractmethod
    def verify_signature(self, raw_body: bytes, headers: Mapping[str, str], url: str) -> bool:
        """True if the webhook really comes from the provider. `url` is the public URL called."""

    @abstractmethod
    def parse_webhook(
        self, payload: dict[str, Any]
    ) -> tuple[list[IncomingMessage], list[DeliveryStatus]]:
        """Turn a webhook payload into provider-agnostic events."""

    def acknowledge(self, accepted: int) -> Response:
        """What the webhook answers (Meta: any 200; Twilio: TwiML)."""
        return JSONResponse({"status": "ok", "accepted": accepted})

    @abstractmethod
    async def send_text(self, business_id: str, to: str, body: str) -> str:
        """Send a text message; returns the provider's message id."""

    @abstractmethod
    async def send_document(
        self, business_id: str, to: str, path: Path, caption: str | None = None
    ) -> str:
        """Send a file (PDF) as a document; returns the provider's message id."""

    @abstractmethod
    async def download_media(self, media_id: str) -> tuple[bytes, str]:
        """Download received media; returns (content, mime type)."""

    async def mark_as_read(self, business_id: str, message_id: str) -> None:  # noqa: B027
        """Optional: show blue ticks to the customer."""

    async def aclose(self) -> None:  # noqa: B027
        """Release network resources."""
