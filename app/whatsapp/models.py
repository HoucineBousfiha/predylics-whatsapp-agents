"""Provider-agnostic WhatsApp events: what the rest of the app works with."""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum


class MessageType(StrEnum):
    TEXT = "text"
    AUDIO = "audio"
    DOCUMENT = "document"
    OTHER = "other"


@dataclass(frozen=True)
class IncomingMessage:
    message_id: str  # unique per message: used for idempotency
    business_id: str  # business number that received it (Meta "phone_number_id")
    sender: str  # customer's WhatsApp number, digits only
    type: MessageType
    text: str | None = None  # text body, or caption of a document
    media_id: str | None = None
    mime_type: str | None = None
    filename: str | None = None
    profile_name: str | None = None
    timestamp: int | None = None


@dataclass(frozen=True)
class DeliveryStatus:
    message_id: str
    business_id: str
    recipient: str
    status: str  # sent | delivered | read | failed
    error_code: int | None = None
    error_title: str | None = None


@dataclass(frozen=True)
class OutgoingMessage:
    business_id: str
    to: str
    type: MessageType
    body: str | None = None
    filename: str | None = None
