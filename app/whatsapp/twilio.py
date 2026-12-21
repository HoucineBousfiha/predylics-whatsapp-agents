"""Twilio provider: WhatsApp through Twilio's Messaging API (sandbox or a Twilio sender).

Differences from Meta, all hidden behind WhatsAppProvider:
- webhooks are forms, signed with X-Twilio-Signature = base64(HMAC-SHA1(auth token,
  URL + sorted name/value pairs));
- numbers look like "whatsapp:+2126..." (we keep digits only, like Meta);
- media is sent by URL: Twilio downloads the PDF from a signed, short-lived link of ours;
- the webhook must answer with TwiML (an empty <Response/>: we reply via the API).
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import logging
import mimetypes
import re
from collections.abc import Mapping
from pathlib import Path
from typing import Any
from urllib.parse import parse_qsl

import httpx
from fastapi import Response

from app.whatsapp.base import WhatsAppError, WhatsAppProvider
from app.whatsapp.media_links import MediaLinkSigner
from app.whatsapp.models import DeliveryStatus, IncomingMessage, MessageType

API_URL = "https://api.twilio.com/2010-04-01"
EMPTY_TWIML = '<?xml version="1.0" encoding="UTF-8"?><Response></Response>'
logger = logging.getLogger(__name__)


def digits(address: str) -> str:
    """'whatsapp:+212 600-000001' -> '212600000001'."""
    return re.sub(r"\D", "", address or "")


def twilio_signature(auth_token: str, url: str, params: Mapping[str, str]) -> str:
    data = url + "".join(name + params[name] for name in sorted(params))
    mac = hmac.new(auth_token.encode(), data.encode(), hashlib.sha1).digest()
    return base64.b64encode(mac).decode()


def parse_twilio_form(form: Mapping[str, str]) -> IncomingMessage | None:
    if "MessageSid" not in form or "From" not in form:
        return None
    common = {
        "message_id": form["MessageSid"],
        "business_id": digits(form.get("To", "")),
        "sender": digits(form["From"]),
        "profile_name": form.get("ProfileName") or None,
    }
    body = form.get("Body") or None
    if int(form.get("NumMedia") or 0) > 0:
        mime = (form.get("MediaContentType0") or "").lower()
        if mime.startswith("audio/"):
            kind = MessageType.AUDIO
        elif mime.startswith(("image/", "video/")):
            kind = MessageType.OTHER
        else:
            kind = MessageType.DOCUMENT
        extension = mimetypes.guess_extension(mime) or ""
        return IncomingMessage(
            type=kind,
            media_id=form.get("MediaUrl0"),
            mime_type=mime,
            filename=f"{form['MessageSid']}{extension}" if kind is MessageType.DOCUMENT else None,
            text=body,
            **common,
        )
    return IncomingMessage(type=MessageType.TEXT, text=body or "", **common)


class TwilioProvider(WhatsAppProvider):
    name = "twilio"

    def __init__(
        self,
        account_sid: str,
        auth_token: str,
        public_base_url: str,
        media_links: MediaLinkSigner,
        client: httpx.AsyncClient | None = None,
    ) -> None:
        self.account_sid = account_sid
        self._auth_token = auth_token
        self.public_base_url = public_base_url.rstrip("/")
        self.media_links = media_links
        self._client = client or httpx.AsyncClient(timeout=30, follow_redirects=True)
        self._auth = httpx.BasicAuth(account_sid, auth_token)

    # ---- webhook

    def decode_body(self, raw_body: bytes) -> dict[str, Any]:
        return dict(parse_qsl(raw_body.decode(), keep_blank_values=True))

    def verify_signature(self, raw_body: bytes, headers: Mapping[str, str], url: str) -> bool:
        header = headers.get("x-twilio-signature")
        if not header or not self._auth_token:
            return False
        expected = twilio_signature(self._auth_token, url, self.decode_body(raw_body))
        return hmac.compare_digest(expected, header)

    def parse_webhook(self, payload):
        message = parse_twilio_form(payload)
        if message is None:  # status callback or unknown event
            status = payload.get("MessageStatus")
            if status:
                return [], [
                    DeliveryStatus(
                        message_id=payload.get("MessageSid", ""),
                        business_id=digits(payload.get("From", "")),
                        recipient=digits(payload.get("To", "")),
                        status=status,
                        error_code=int(payload["ErrorCode"]) if payload.get("ErrorCode") else None,
                    )
                ]
            return [], []
        return [message], []

    def acknowledge(self, accepted: int) -> Response:
        return Response(content=EMPTY_TWIML, media_type="application/xml")

    # ---- sending

    async def _create_message(self, business_id: str, to: str, **fields: str) -> str:
        data = {"From": f"whatsapp:+{business_id}", "To": f"whatsapp:+{to}", **fields}
        response = await self._client.post(
            f"{API_URL}/Accounts/{self.account_sid}/Messages.json", data=data, auth=self._auth
        )
        if response.is_error:
            raise WhatsAppError(f"Twilio API {response.status_code}: {response.text[:300]}")
        return response.json()["sid"]

    async def send_text(self, business_id: str, to: str, body: str) -> str:
        return await self._create_message(business_id, to, Body=body)

    async def send_document(
        self, business_id: str, to: str, path: Path, caption: str | None = None
    ) -> str:
        if not path.is_file():
            raise WhatsAppError(f"file not found: {path}")
        url = f"{self.public_base_url}/media/{self.media_links.sign(path)}"
        return await self._create_message(business_id, to, Body=caption or "", MediaUrl=url)

    async def download_media(self, media_id: str) -> tuple[bytes, str]:
        """`media_id` is Twilio's MediaUrl0; it requires the account credentials."""
        response = await self._client.get(media_id, auth=self._auth)
        if response.is_error:
            raise WhatsAppError(f"Twilio media {response.status_code}")
        mime = response.headers.get("content-type", "application/octet-stream").split(";")[0]
        return response.content, mime

    async def aclose(self) -> None:
        await self._client.aclose()
