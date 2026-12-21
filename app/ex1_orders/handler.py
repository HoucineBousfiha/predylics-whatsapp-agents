"""Exercise 1 entry point. Phase 2: echo. The AI agent replaces this in Phase 4."""

from app.whatsapp.base import WhatsAppProvider
from app.whatsapp.models import IncomingMessage, MessageType


async def handle_message(message: IncomingMessage, provider: WhatsAppProvider) -> None:
    if message.type is MessageType.TEXT:
        reply = f"PIOLET (echo) : {message.text}"
    else:
        reply = f"PIOLET (echo) : message de type « {message.type} » bien recu."
    await provider.send_text(message.business_id, message.sender, reply)
