"""Routes each incoming message to the right exercise, by the business number it was sent to."""

from __future__ import annotations

import logging
from collections.abc import Awaitable, Callable

from app.config import Settings
from app.ex2_medical.registry import DoctorRegistry
from app.whatsapp.base import WhatsAppProvider
from app.whatsapp.models import IncomingMessage

Handler = Callable[[IncomingMessage, WhatsAppProvider], Awaitable[None]]
logger = logging.getLogger(__name__)


class MessageRouter:
    """PIOLET number -> Ex1. Doctor's number (read live from doctor.yaml) -> Ex2."""

    def __init__(
        self,
        ex1_number: str | None,
        doctor: DoctorRegistry,
        ex1_handler: Handler,
        ex2_handler: Handler,
    ) -> None:
        self.ex1_number = ex1_number
        self.doctor = doctor
        self.ex1_handler = ex1_handler
        self.ex2_handler = ex2_handler

    def handler_for(self, business_id: str) -> Handler | None:
        if self.ex1_number and business_id == self.ex1_number:
            return self.ex1_handler
        if business_id == self.doctor.current().doctor.phone_number_id:
            return self.ex2_handler
        return None

    async def dispatch(self, message: IncomingMessage, provider: WhatsAppProvider) -> None:
        handler = self.handler_for(message.business_id)
        if handler is None:
            logger.warning("no exercise configured for business number %s", message.business_id)
            return
        await handler(message, provider)


def build_router(
    settings: Settings, doctor: DoctorRegistry, ex1_handler: Handler, ex2_handler: Handler
) -> MessageRouter:
    if doctor.current().doctor.phone_number_id == settings.ex1_phone_number_id:
        logger.warning("the doctor's number equals the PIOLET number: Ex1 handles it")
    return MessageRouter(settings.ex1_phone_number_id, doctor, ex1_handler, ex2_handler)
