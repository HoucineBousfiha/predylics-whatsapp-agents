"""Hybrid demo provider: simulator in, real WhatsApp out.

Used when the WhatsApp account can send but cannot receive (e.g. Infobip's free-trial shared
number never forwards inbound messages). Incoming messages come from `scripts/simulate.py`
(Meta-format, HMAC-signed, local media) exactly like the console provider; every reply is
ALSO sent for real through Infobip to the customer's phone. Refused in production.
"""

from __future__ import annotations

from pathlib import Path

from app.whatsapp.console import ConsoleProvider
from app.whatsapp.infobip import InfobipProvider


class HybridProvider(ConsoleProvider):
    name = "hybrid"

    def __init__(self, media_root: Path, app_secret: str | None, outbound: InfobipProvider) -> None:
        super().__init__(media_root=media_root, app_secret=app_secret)
        self.outbound = outbound
        self.media_links = outbound.media_links  # Infobip fetches PDFs from /media/<token>

    async def send_text(self, business_id: str, to: str, body: str) -> str:
        message_id = await self.outbound.send_text(business_id, to, body)
        await super().send_text(business_id, to, body)  # also shown in the simulator
        return message_id

    async def send_document(
        self, business_id: str, to: str, path: Path, caption: str | None = None
    ) -> str:
        message_id = await self.outbound.send_document(business_id, to, path, caption)
        await super().send_document(business_id, to, path, caption)
        return message_id

    async def aclose(self) -> None:
        await self.outbound.aclose()
