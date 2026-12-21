"""Routes each incoming message to the right exercise, by the business number it was sent to."""

from __future__ import annotations

import logging
from collections.abc import Awaitable, Callable

from app.config import DoctorConfig, Settings
from app.ex1_orders.handler import handle_message as handle_ex1
from app.ex2_medical.handler import handle_message as handle_ex2
from app.whatsapp.base import WhatsAppProvider
from app.whatsapp.models import IncomingMessage

Handler = Callable[[IncomingMessage, WhatsAppProvider], Awaitable[None]]
logger = logging.getLogger(__name__)


class MessageRouter:
    def __init__(self, routes: dict[str, Handler]) -> None:
        self.routes = routes

    async def dispatch(self, message: IncomingMessage, provider: WhatsAppProvider) -> None:
        handler = self.routes.get(message.business_id)
        if handler is None:
            logger.warning("no exercise configured for business number %s", message.business_id)
            return
        await handler(message, provider)


def build_router(settings: Settings, doctor: DoctorConfig) -> MessageRouter:
    routes: dict[str, Handler] = {}
    if settings.ex1_phone_number_id:
        routes[settings.ex1_phone_number_id] = handle_ex1
    doctor_number = doctor.doctor.phone_number_id
    if doctor_number in routes:
        logger.warning(
            "the doctor's number equals the PIOLET number (%s): Ex1 handles it", doctor_number
        )
    else:
        routes[doctor_number] = handle_ex2
    return MessageRouter(routes)
