"""The interface every WhatsApp provider implements (Meta Cloud API, console, Twilio...)."""

from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from app.whatsapp.models import DeliveryStatus, IncomingMessage


class WhatsAppError(RuntimeError):
    """The provider refused or failed a request."""


class WhatsAppProvider(ABC):
    name: str

    @abstractmethod
    def verify_signature(self, raw_body: bytes, headers: Mapping[str, str]) -> bool:
        """True if the webhook really comes from the provider."""

    @abstractmethod
    def parse_webhook(
        self, payload: dict[str, Any]
    ) -> tuple[list[IncomingMessage], list[DeliveryStatus]]:
        """Turn a raw webhook payload into provider-agnostic events."""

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
