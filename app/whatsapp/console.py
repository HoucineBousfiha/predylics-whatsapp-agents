"""Local development provider: Meta-format webhooks in, replies recorded instead of sent.

Used by `scripts/simulate.py` so the whole flow can be tested without WhatsApp.
"""

from __future__ import annotations

import logging
import mimetypes
import uuid
from collections.abc import Mapping
from pathlib import Path

from app.whatsapp.base import WhatsAppError, WhatsAppProvider
from app.whatsapp.meta import parse_meta_payload, verify_meta_signature
from app.whatsapp.models import MessageType, OutgoingMessage

logger = logging.getLogger(__name__)
LOCAL_MEDIA_PREFIX = "local:"


class ConsoleProvider(WhatsAppProvider):
    name = "console"

    def __init__(self, media_root: Path, app_secret: str | None = None) -> None:
        self._media_root = media_root.resolve()
        self._app_secret = app_secret
        self.outbox: list[OutgoingMessage] = []

    def verify_signature(self, raw_body: bytes, headers: Mapping[str, str], url: str) -> bool:
        if not self._app_secret:  # no secret configured locally: accept unsigned simulator calls
            return True
        return verify_meta_signature(raw_body, headers.get("x-hub-signature-256"), self._app_secret)

    def parse_webhook(self, payload):
        return parse_meta_payload(payload)

    async def send_text(self, business_id: str, to: str, body: str) -> str:
        self.outbox.append(OutgoingMessage(business_id, to, MessageType.TEXT, body=body))
        logger.info("[console] -> %s: %s", to, body)
        return f"console-{uuid.uuid4().hex}"

    async def send_document(
        self, business_id: str, to: str, path: Path, caption: str | None = None
    ) -> str:
        if not path.is_file():
            raise WhatsAppError(f"file not found: {path}")
        self.outbox.append(
            OutgoingMessage(business_id, to, MessageType.DOCUMENT, body=caption, filename=path.name)
        )
        logger.info("[console] -> %s: [document %s] %s", to, path.name, caption or "")
        return f"console-{uuid.uuid4().hex}"

    async def download_media(self, media_id: str) -> tuple[bytes, str]:
        """Simulator media ids look like `local:samples/bilan-P01.pdf` (inside the project)."""
        if not media_id.startswith(LOCAL_MEDIA_PREFIX):
            raise WhatsAppError(f"console provider can only read local media, got {media_id!r}")
        path = (self._media_root / media_id.removeprefix(LOCAL_MEDIA_PREFIX)).resolve()
        if not path.is_relative_to(self._media_root) or not path.is_file():
            raise WhatsAppError(f"media not found or outside the project: {media_id!r}")
        return path.read_bytes(), mimetypes.guess_type(path.name)[0] or "application/octet-stream"

    def drain(self, to: str | None = None) -> list[OutgoingMessage]:
        """Return and remove queued messages (all, or only those for one recipient)."""
        taken = [m for m in self.outbox if to is None or m.to == to]
        self.outbox = [m for m in self.outbox if m not in taken]
        return taken
