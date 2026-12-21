"""WhatsApp webhook: verification handshake, signed event reception, background processing."""

from __future__ import annotations

import hmac
import json
import logging

from fastapi import APIRouter, BackgroundTasks, HTTPException, Query, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import PlainTextResponse

from app.common.dedupe import claim_message
from app.config import secret_value
from app.whatsapp.console import ConsoleProvider
from app.whatsapp.models import IncomingMessage

router = APIRouter()
logger = logging.getLogger(__name__)


@router.get("/webhook", response_class=PlainTextResponse)
def verify_webhook(
    request: Request,
    mode: str = Query("", alias="hub.mode"),
    token: str = Query("", alias="hub.verify_token"),
    challenge: str = Query("", alias="hub.challenge"),
) -> str:
    """Meta calls this once when the webhook URL is configured."""
    expected = secret_value(request.app.state.settings.whatsapp_verify_token)
    if mode == "subscribe" and expected and hmac.compare_digest(token, expected):
        return challenge
    raise HTTPException(status_code=403, detail="verification failed")


@router.post("/webhook")
async def receive_webhook(request: Request, background: BackgroundTasks) -> dict:
    state = request.app.state
    raw = await request.body()
    if not state.provider.verify_signature(raw, request.headers):
        logger.warning("webhook rejected: invalid signature")
        raise HTTPException(status_code=401, detail="invalid signature")
    try:
        payload = json.loads(raw)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail="invalid JSON") from exc

    messages, statuses = state.provider.parse_webhook(payload)
    for status in statuses:
        if status.status == "failed":
            logger.warning(
                "delivery FAILED to %s: %s %s",
                status.recipient,
                status.error_code,
                status.error_title,
            )
        else:
            logger.info("delivery %s to %s", status.status, status.recipient)

    accepted = 0
    for message in messages:
        if await run_in_threadpool(claim_message, state.db, message.message_id):
            background.add_task(process_message, request.app, message)
            accepted += 1
        else:
            logger.info("duplicate message %s ignored", message.message_id)
    # Answer fast: Meta retries when the webhook is slow. Work happens after the response.
    return {"status": "ok", "accepted": accepted}


async def process_message(app, message: IncomingMessage) -> None:
    state = app.state
    logger.info(
        "message %s from %s to %s (%s)",
        message.message_id,
        message.sender,
        message.business_id,
        message.type,
    )
    try:
        await state.provider.mark_as_read(message.business_id, message.message_id)
        await state.router.dispatch(message, state.provider)
    except Exception:
        logger.exception("failed to process message %s", message.message_id)


@router.get("/dev/outbox")
def dev_outbox(request: Request, to: str | None = None) -> list[dict]:
    """Local simulator only: replies the bot 'sent' (console provider)."""
    provider = request.app.state.provider
    if not isinstance(provider, ConsoleProvider):
        raise HTTPException(status_code=404)
    return [
        {"to": m.to, "type": m.type, "body": m.body, "filename": m.filename}
        for m in provider.drain(to)
    ]
