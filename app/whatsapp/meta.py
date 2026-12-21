"""Meta WhatsApp Cloud API provider."""

from __future__ import annotations

import hashlib
import hmac
import logging
import mimetypes
from collections.abc import Mapping
from pathlib import Path
from typing import Any

import httpx

from app.whatsapp.base import WhatsAppError, WhatsAppProvider
from app.whatsapp.models import DeliveryStatus, IncomingMessage, MessageType

GRAPH_URL = "https://graph.facebook.com"
logger = logging.getLogger(__name__)


def verify_meta_signature(raw_body: bytes, header: str | None, app_secret: str) -> bool:
    """Check `X-Hub-Signature-256: sha256=<hex>` = HMAC-SHA256(raw body, App Secret)."""
    if not app_secret or not header or not header.startswith("sha256="):
        return False
    expected = hmac.new(app_secret.encode(), raw_body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, header.removeprefix("sha256="))


def parse_meta_payload(
    payload: dict[str, Any],
) -> tuple[list[IncomingMessage], list[DeliveryStatus]]:
    messages: list[IncomingMessage] = []
    statuses: list[DeliveryStatus] = []
    for entry in payload.get("entry", []):
        for change in entry.get("changes", []):
            if change.get("field") != "messages":
                continue
            value = change.get("value", {})
            business_id = str(value.get("metadata", {}).get("phone_number_id", ""))
            names = {
                c.get("wa_id"): c.get("profile", {}).get("name") for c in value.get("contacts", [])
            }
            for raw in value.get("messages", []):
                messages.append(_parse_message(raw, business_id, names))
            for raw in value.get("statuses", []):
                error = (raw.get("errors") or [{}])[0]
                statuses.append(
                    DeliveryStatus(
                        message_id=raw.get("id", ""),
                        business_id=business_id,
                        recipient=raw.get("recipient_id", ""),
                        status=raw.get("status", ""),
                        error_code=error.get("code"),
                        error_title=error.get("title"),
                    )
                )
    return messages, statuses


def _parse_message(
    raw: dict[str, Any], business_id: str, names: dict[str, str | None]
) -> IncomingMessage:
    sender = raw.get("from", "")
    common = {
        "message_id": raw["id"],
        "business_id": business_id,
        "sender": sender,
        "profile_name": names.get(sender),
        "timestamp": int(raw["timestamp"]) if raw.get("timestamp") else None,
    }
    kind = raw.get("type")
    if kind == "text":
        return IncomingMessage(type=MessageType.TEXT, text=raw["text"]["body"], **common)
    if kind == "audio":
        audio = raw["audio"]
        return IncomingMessage(
            type=MessageType.AUDIO,
            media_id=audio.get("id"),
            mime_type=audio.get("mime_type"),
            **common,
        )
    if kind == "document":
        doc = raw["document"]
        return IncomingMessage(
            type=MessageType.DOCUMENT,
            media_id=doc.get("id"),
            mime_type=doc.get("mime_type"),
            filename=doc.get("filename"),
            text=doc.get("caption"),
            **common,
        )
    return IncomingMessage(type=MessageType.OTHER, **common)


class MetaCloudProvider(WhatsAppProvider):
    name = "meta"

    def __init__(
        self,
        token: str,
        app_secret: str,
        api_version: str = "v25.0",
        client: httpx.AsyncClient | None = None,
    ) -> None:
        self._app_secret = app_secret
        self._base = f"{GRAPH_URL}/{api_version}"
        self._client = client or httpx.AsyncClient(timeout=30)
        self._auth = {"Authorization": f"Bearer {token}"}

    def verify_signature(self, raw_body: bytes, headers: Mapping[str, str], url: str) -> bool:
        return verify_meta_signature(raw_body, headers.get("x-hub-signature-256"), self._app_secret)

    def parse_webhook(self, payload):
        return parse_meta_payload(payload)

    async def _request(self, method: str, url: str, **kwargs: Any) -> httpx.Response:
        response = await self._client.request(method, url, headers=self._auth, **kwargs)
        if response.is_error:
            raise WhatsAppError(f"Meta API {response.status_code}: {response.text[:300]}")
        return response

    async def _send(self, business_id: str, message: dict[str, Any]) -> str:
        body = {"messaging_product": "whatsapp", "recipient_type": "individual", **message}
        response = await self._request("POST", f"{self._base}/{business_id}/messages", json=body)
        return response.json()["messages"][0]["id"]

    async def send_text(self, business_id: str, to: str, body: str) -> str:
        return await self._send(
            business_id, {"to": to, "type": "text", "text": {"preview_url": False, "body": body}}
        )

    async def send_document(
        self, business_id: str, to: str, path: Path, caption: str | None = None
    ) -> str:
        mime = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
        upload = await self._request(
            "POST",
            f"{self._base}/{business_id}/media",
            data={"messaging_product": "whatsapp", "type": mime},
            files={"file": (path.name, path.read_bytes(), mime)},
        )
        document: dict[str, Any] = {"id": upload.json()["id"], "filename": path.name}
        if caption:
            document["caption"] = caption
        return await self._send(business_id, {"to": to, "type": "document", "document": document})

    async def download_media(self, media_id: str) -> tuple[bytes, str]:
        info = (await self._request("GET", f"{self._base}/{media_id}")).json()
        content = await self._request("GET", info["url"])
        return content.content, info.get("mime_type", "application/octet-stream")

    async def mark_as_read(self, business_id: str, message_id: str) -> None:
        try:
            await self._request(
                "POST",
                f"{self._base}/{business_id}/messages",
                json={"messaging_product": "whatsapp", "status": "read", "message_id": message_id},
            )
        except (WhatsAppError, httpx.HTTPError) as exc:  # blue ticks are nice-to-have
            logger.warning("mark_as_read failed: %s", exc)

    async def aclose(self) -> None:
        await self._client.aclose()
