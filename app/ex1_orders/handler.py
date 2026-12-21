"""Exercise 1 entry point: one WhatsApp message in, one reply out.

Order of decisions (cheapest and safest first):
1. "Je valide le devis N" -> code confirms and reserves (the LLM is never asked).
2. "Annuler"              -> code cancels the active quote.
3. Anything else          -> the AI agent; if it created a quote, the reply is the exact
                             quote template, otherwise the agent's short answer.
"""

from __future__ import annotations

import logging
from typing import Protocol

from app.ex1_orders.agent import OrderAgent
from app.ex1_orders.conversation import ConversationStore
from app.ex1_orders.intents import is_cancel, is_courtesy, parse_validation
from app.ex1_orders.messages import (
    COURTESY,
    cancel_message,
    confirmation_message,
    quote_message,
    render_error,
)
from app.ex1_orders.orders import OrderError, OrderService
from app.whatsapp.base import WhatsAppProvider
from app.whatsapp.models import IncomingMessage, MessageType

logger = logging.getLogger(__name__)

AI_DISABLED = (
    "L'assistant n'est pas encore configuré. Vous pouvez toutefois écrire "
    "« Je valide le devis N » ou « Annuler »."
)
CLARIFY = "Pouvez-vous préciser votre demande (produit et quantité en pièces ou en m²) ?"
TECHNICAL_ERROR = "Désolé, petit souci technique de mon côté. Pouvez-vous renvoyer votre message ?"
UNSUPPORTED = "Je peux traiter les messages texte et les notes vocales. Que vous faut-il ?"
VOICE_UNAVAILABLE = "Je ne peux pas écouter cette note vocale. Pouvez-vous écrire votre demande ?"


class Transcriber(Protocol):
    async def transcribe(self, audio: bytes, mime_type: str) -> str: ...


class Ex1Assistant:
    def __init__(
        self,
        orders: OrderService,
        conversations: ConversationStore,
        agent: OrderAgent | None,
        transcriber: Transcriber | None = None,
    ) -> None:
        self.orders = orders
        self.conversations = conversations
        self.agent = agent
        self.transcriber = transcriber

    async def handle_message(self, message: IncomingMessage, provider: WhatsAppProvider) -> None:
        text = await self._text_of(message, provider)
        if text is None:
            reply = VOICE_UNAVAILABLE if message.type is MessageType.AUDIO else UNSUPPORTED
        else:
            reply = await self.respond(message.sender, text, message.profile_name)
            if message.type is MessageType.AUDIO:
                # show what was understood: the customer can correct a transcription mistake
                reply = f"🎙️ J'ai compris : « {text} »\n\n{reply}"
        await provider.send_text(message.business_id, message.sender, reply)

    async def respond(self, customer: str, text: str, customer_name: str | None = None) -> str:
        number = parse_validation(text)
        if number is not None:
            try:
                reply = confirmation_message(self.orders.confirm_quote(customer, number))
            except OrderError as exc:
                reply = render_error(exc)
        elif is_cancel(text):
            reply = cancel_message(self.orders.cancel_active_quote(customer))
        elif is_courtesy(text):
            reply = COURTESY
        elif self.agent is None:
            reply = AI_DISABLED
        else:
            try:
                result = await self.agent.reply(
                    customer, text, self.conversations.history(customer), customer_name
                )
                reply = quote_message(result.quote) if result.quote else (result.text or CLARIFY)
            except Exception:
                logger.exception("agent failed for %s", customer)
                reply = TECHNICAL_ERROR
        self.conversations.append(customer, text, reply)
        return reply

    async def _text_of(self, message: IncomingMessage, provider: WhatsAppProvider) -> str | None:
        if message.type is MessageType.TEXT:
            return message.text or ""
        if message.type is MessageType.AUDIO and self.transcriber and message.media_id:
            try:
                audio, mime = await provider.download_media(message.media_id)
                text = (await self.transcriber.transcribe(audio, mime)).strip()
            except Exception:
                logger.exception("voice note %s could not be transcribed", message.message_id)
                return None
            logger.info("voice note %s transcribed: %r", message.message_id, text)
            return text or None
        return None
