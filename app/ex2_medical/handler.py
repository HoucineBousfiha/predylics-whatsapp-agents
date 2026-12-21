"""Exercise 2: lab result in -> the doctor's pre-authorised prescription out, same conversation.

Every check must pass before anything is sent:
1. the sender's number belongs to a registered patient        (otherwise: neutral reply)
2. the message is a readable PDF
3. the patient ID printed in the PDF is the sender's own ID    (no cross-patient sends)
4. the doctor has authorised this patient's prescription
5. this prescription version was not already sent to them      (delivery ledger)
The document always goes to the registered number of the patient who sent the result.
"""

from __future__ import annotations

import hashlib
import logging

from app.ex1_orders.intents import is_courtesy
from app.ex2_medical import messages
from app.ex2_medical.ledger import AlreadyDelivered, DeliveryLedger
from app.ex2_medical.pdf_check import UnreadableDocument, patient_ids
from app.ex2_medical.registry import DoctorRegistry
from app.whatsapp.base import WhatsAppProvider
from app.whatsapp.models import IncomingMessage, MessageType

logger = logging.getLogger(__name__)


def _is_pdf(message: IncomingMessage) -> bool:
    """False only when the metadata says it is not a PDF. Some providers (Infobip) send no
    metadata: then the PDF parser decides after download (UNREADABLE if it is not a PDF)."""
    if not message.mime_type and not message.filename:
        return True
    mime = (message.mime_type or "").lower()
    return mime == "application/pdf" or (message.filename or "").lower().endswith(".pdf")


class PrescriptionRelay:
    def __init__(self, registry: DoctorRegistry, ledger: DeliveryLedger) -> None:
        self.registry = registry
        self.ledger = ledger

    async def handle_message(self, message: IncomingMessage, provider: WhatsAppProvider) -> None:
        reply = await self._process(message, provider)
        if reply:
            await provider.send_text(message.business_id, message.sender, reply)

    def _text_reply(self, patient_id: str, message: IncomingMessage) -> str:
        """Fixed, context-aware texts (no LLM on the medical number: predictable by design)."""
        sent = [d.sent_at for d in self.ledger.deliveries(patient_id) if d.sent_at]
        name = message.profile_name
        if message.type is MessageType.TEXT and is_courtesy(message.text or ""):
            return messages.thanks(name, delivered=bool(sent))
        if sent and message.type is MessageType.TEXT:
            return messages.after_delivery(name, max(sent))
        return messages.send_pdf(name)

    async def _process(self, message: IncomingMessage, provider: WhatsAppProvider) -> str | None:
        config = self.registry.current()
        patient = config.by_whatsapp(message.sender)
        if patient is None:
            logger.warning("ex2: unregistered sender %s", message.sender)
            return messages.UNKNOWN_SENDER
        if message.type is not MessageType.DOCUMENT or not message.media_id:
            return self._text_reply(patient.patient_id, message)
        if not _is_pdf(message):
            return messages.NOT_PDF

        try:
            content, _mime = await provider.download_media(message.media_id)
            found = patient_ids(content)
        except UnreadableDocument as exc:
            logger.warning("ex2: unreadable document from %s: %s", patient.patient_id, exc)
            return messages.UNREADABLE
        except Exception:
            logger.exception("ex2: download failed for %s", message.message_id)
            return messages.TEMPORARY_ISSUE
        if not found:
            logger.warning("ex2: no patient id in document from %s", patient.patient_id)
            return messages.UNVERIFIABLE
        if found != {patient.patient_id}:
            logger.warning(
                "ex2: MISMATCH sender is %s but document is for %s — nothing sent",
                patient.patient_id,
                sorted(found),
            )
            return messages.MISMATCH
        if not patient.authorized:
            logger.info("ex2: prescription for %s not authorised yet", patient.patient_id)
            return messages.NOT_AUTHORIZED

        try:
            prescription = patient.prescription.read_bytes()
        except OSError:
            logger.exception("ex2: prescription file missing for %s", patient.patient_id)
            return messages.TEMPORARY_ISSUE
        digest = hashlib.sha256(prescription).hexdigest()

        claim = self.ledger.claim(patient.patient_id, digest, patient.whatsapp, message.message_id)
        if isinstance(claim, AlreadyDelivered):
            logger.info("ex2: prescription for %s already delivered", patient.patient_id)
            return messages.already_sent(claim.sent_at)

        recipient = patient.whatsapp  # == message.sender, verified by the registry lookup
        try:
            provider_id = await provider.send_document(
                message.business_id,
                recipient,
                patient.prescription,
                caption=messages.prescription_caption(config.doctor.name, message.profile_name),
            )
        except Exception:
            logger.exception("ex2: sending prescription to %s failed", patient.patient_id)
            self.ledger.release(claim)
            return messages.TEMPORARY_ISSUE
        self.ledger.mark_sent(claim, provider_id)
        logger.info(
            "ex2: prescription %s sent to %s", patient.prescription.name, patient.patient_id
        )
        return None  # the document and its caption are the reply
