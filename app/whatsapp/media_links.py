"""Short-lived signed links to local files.

Twilio sends media by fetching a public URL (Meta gets the file uploaded instead). To send a
prescription through Twilio we expose it at /media/<token>, where the token names the file,
expires after a few minutes and is signed with HMAC-SHA256: only this server can create one,
so nobody can guess or list other files.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import time
from pathlib import Path

DEFAULT_TTL_SECONDS = 15 * 60


class InvalidMediaLink(ValueError):
    pass


def _b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def _unb64(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


class MediaLinkSigner:
    def __init__(self, key: str, ttl_seconds: int = DEFAULT_TTL_SECONDS) -> None:
        if not key:
            raise ValueError("a signing key is required")
        self._key = hashlib.sha256(b"media-links:" + key.encode()).digest()
        self.ttl_seconds = ttl_seconds

    def _mac(self, payload: str) -> str:
        return _b64(hmac.new(self._key, payload.encode(), hashlib.sha256).digest())

    def sign(self, path: Path, now: float | None = None) -> str:
        expires = int((now or time.time()) + self.ttl_seconds)
        payload = _b64(json.dumps({"p": str(path.resolve()), "e": expires}).encode())
        return f"{payload}.{self._mac(payload)}"

    def verify(self, token: str, now: float | None = None) -> Path:
        try:
            payload, mac = token.split(".", 1)
            if not hmac.compare_digest(mac, self._mac(payload)):
                raise InvalidMediaLink("bad signature")
            data = json.loads(_unb64(payload))
        except (ValueError, KeyError) as exc:
            raise InvalidMediaLink(str(exc)) from exc
        if (now or time.time()) > data["e"]:
            raise InvalidMediaLink("expired")
        path = Path(data["p"])
        if not path.is_file():
            raise InvalidMediaLink("file not found")
        return path
