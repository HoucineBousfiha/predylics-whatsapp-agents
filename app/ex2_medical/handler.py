"""Exercise 2 entry point. Phase 2: echo. The prescription flow replaces this in Phase 7."""

from app.whatsapp.base import WhatsAppProvider
from app.whatsapp.models import IncomingMessage


async def handle_message(message: IncomingMessage, provider: WhatsAppProvider) -> None:
    reply = f"Cabinet medical (echo) : message de type « {message.type} » bien recu."
    await provider.send_text(message.business_id, message.sender, reply)
