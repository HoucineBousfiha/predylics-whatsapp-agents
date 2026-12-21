"""Infobip provider: WhatsApp through Infobip's API (free-trial shared test sender or own sender).

Differences from Meta, all hidden behind WhatsAppProvider:
- inbound messages arrive as {"results": [...]} through a subscription (Developer Tools >
  Subscription Management); delivery and seen reports use the same envelope;
- webhooks are not signed: the subscription URL carries a secret (?token=...) and/or the
  notification profile sends HTTP Basic auth; both are checked against INFOBIP_WEBHOOK_SECRET;
- the API key goes in "Authorization: App <key>", on a per-account base URL;
- documents are sent by URL: Infobip downloads the PDF from a signed, short-lived link of ours;
- received media is a URL on the Infobip API, downloaded with the API key.
"""

from __future__ import annotations

import base64
import binascii
import hmac
import logging
from collections.abc import Mapping
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlsplit

import httpx

from app.whatsapp.base import WhatsAppError, WhatsAppProvider
from app.whatsapp.media_links import MediaLinkSigner
from app.whatsapp.models import DeliveryStatus, IncomingMessage, MessageType
from app.whatsapp.twilio import digits

logger = logging.getLogger(__name__)

_TYPES = {
    "TEXT": MessageType.TEXT,
    "VOICE": MessageType.AUDIO,
    "AUDIO": MessageType.AUDIO,
    "DOCUMENT": MessageType.DOCUMENT,
}
# Infobip status groups -> the words the rest of the app uses
_STATUS = {
    "PENDING": "sent",
    "DELIVERED": "delivered",
    "UNDELIVERABLE": "failed",
    "EXPIRED": "failed",
    "REJECTED": "failed",
}


def normalize_base_url(base_url: str) -> str:
    base_url = base_url.strip().rstrip("/")
    return base_url if base_url.startswith("http") else f"https://{base_url}"


def parse_infobip_result(result: Mapping[str, Any]) -> IncomingMessage | DeliveryStatus | None:
    """One element of the webhook's "results" array -> a message, a status, or None."""
    message = result.get("message")
    if isinstance(message, Mapping):
        kind = _TYPES.get(str(message.get("type", "")).upper(), MessageType.OTHER)
        text = message.get("text") if kind is MessageType.TEXT else message.get("caption")
        contact = result.get("contact") or {}
        return IncomingMessage(
            message_id=str(result.get("messageId") or ""),
            business_id=digits(str(result.get("to", ""))),
            sender=digits(str(result.get("from", ""))),
            type=kind,
            text=text if kind is not MessageType.TEXT else (text or ""),
            media_id=message.get("url")
            if kind in (MessageType.AUDIO, MessageType.DOCUMENT)
            else None,
            profile_name=contact.get("name") or None,
        )
    status = result.get("status")
    if isinstance(status, Mapping) and result.get("messageId"):
        error = result.get("error") or {}
        failed = _STATUS.get(str(status.get("groupName", "")).upper()) == "failed"
        return DeliveryStatus(
            message_id=str(result["messageId"]),
            business_id=digits(str(result.get("from", ""))),
            recipient=digits(str(result.get("to", ""))),
            status=_STATUS.get(str(status.get("groupName", "")).upper(), "sent"),
            error_code=error.get("id") if failed else None,
            error_title=(error.get("description") or status.get("description")) if failed else None,
        )
    return None  # seen report or unknown event


def _basic_password(headers: Mapping[str, str]) -> str | None:
    header = headers.get("authorization") or ""
    if not header.lower().startswith("basic "):
        return None
    try:
        decoded = base64.b64decode(header[6:].strip(), validate=True).decode()
    except (binascii.Error, UnicodeDecodeError):
        return None
    return decoded.partition(":")[2]


class InfobipProvider(WhatsAppProvider):
    name = "infobip"

    def __init__(
        self,
        api_key: str,
        base_url: str,
        webhook_secret: str,
        public_base_url: str,
        media_links: MediaLinkSigner,
        client: httpx.AsyncClient | None = None,
    ) -> None:
        self.base_url = normalize_base_url(base_url)
        self._webhook_secret = webhook_secret
        self.public_base_url = public_base_url.rstrip("/")
        self.media_links = media_links
        self._client = client or httpx.AsyncClient(timeout=30, follow_redirects=True)
        self._headers = {"Authorization": f"App {api_key}", "Accept": "application/json"}

    # ---- webhook

    def verify_signature(self, raw_body: bytes, headers: Mapping[str, str], url: str) -> bool:
        if not self._webhook_secret:
            return False
        candidates = parse_qs(urlsplit(url).query).get("token", [])
        password = _basic_password(headers)
        if password is not None:
            candidates.append(password)
        return any(hmac.compare_digest(c, self._webhook_secret) for c in candidates)

    def parse_webhook(self, payload):
        messages: list[IncomingMessage] = []
        statuses: list[DeliveryStatus] = []
        for result in payload.get("results") or []:
            event = parse_infobip_result(result) if isinstance(result, Mapping) else None
            if isinstance(event, IncomingMessage) and event.message_id:
                messages.append(event)
            elif isinstance(event, DeliveryStatus):
                statuses.append(event)
        return messages, statuses

    # ---- sending

    async def _send(self, kind: str, business_id: str, to: str, content: dict[str, Any]) -> str:
        response = await self._client.post(
            f"{self.base_url}/whatsapp/1/message/{kind}",
            json={"from": business_id, "to": to, "content": content},
            headers=self._headers,
        )
        if response.is_error:
            raise WhatsAppError(f"Infobip API {response.status_code}: {response.text[:300]}")
        data = response.json()
        status = (data.get("status") or {}).get("groupName", "")
        if status.upper() == "REJECTED":
            raise WhatsAppError(f"Infobip rejected the message: {data['status']}")
        return str(data.get("messageId", ""))

    async def send_text(self, business_id: str, to: str, body: str) -> str:
        return await self._send("text", business_id, to, {"text": body[:4096]})

    async def send_document(
        self, business_id: str, to: str, path: Path, caption: str | None = None
    ) -> str:
        if not path.is_file():
            raise WhatsAppError(f"file not found: {path}")
        content: dict[str, Any] = {
            "mediaUrl": f"{self.public_base_url}/media/{self.media_links.sign(path)}",
            "filename": path.name,
        }
        if caption:
            content["caption"] = caption[:3000]
        return await self._send("document", business_id, to, content)

    async def download_media(self, media_id: str) -> tuple[bytes, str]:
        """`media_id` is the message's "url": an Infobip API address that needs the API key."""
        if urlsplit(media_id).netloc != urlsplit(self.base_url).netloc:
            # never send the API key to a host other than our Infobip base URL
            raise WhatsAppError("media URL is not on the Infobip base URL")
        response = await self._client.get(media_id, headers=self._headers)
        if response.is_error:
            raise WhatsAppError(f"Infobip media {response.status_code}")
        mime = response.headers.get("content-type", "application/octet-stream").split(";")[0]
        return response.content, mime

    async def mark_as_read(self, business_id: str, message_id: str) -> None:
        url = f"{self.base_url}/whatsapp/1/senders/{business_id}/message/{message_id}/read"
        try:
            response = await self._client.post(url, headers=self._headers)
            if response.is_error:
                logger.info("mark as read refused (%s)", response.status_code)
        except httpx.HTTPError as exc:
            logger.info("mark as read failed: %s", exc)

    async def aclose(self) -> None:
        await self._client.aclose()
