"""FastAPI entry point."""

import asyncio
import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from anthropic import AsyncAnthropic
from fastapi import FastAPI

from app import __version__
from app.common.db import Database
from app.config import get_settings, secret_value, validate_startup
from app.ex1_orders.agent import OrderAgent
from app.ex1_orders.conversation import ConversationStore
from app.ex1_orders.handler import Ex1Assistant
from app.ex1_orders.orders import OrderService
from app.ex1_orders.transcribe import WhisperTranscriber
from app.ex2_medical.handler import PrescriptionRelay
from app.ex2_medical.ledger import DeliveryLedger
from app.ex2_medical.registry import DoctorRegistry
from app.router import build_router
from app.whatsapp import build_provider
from app.whatsapp.webhook import router as webhook_router


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    settings = get_settings()
    logging.basicConfig(
        level=settings.log_level, format="%(asctime)s %(levelname)s %(name)s: %(message)s"
    )
    catalog, _doctor = validate_startup(settings)
    db = Database(settings.database_url)
    db.create_all()
    orders = OrderService(db, catalog)
    orders.seed_stock()
    provider = build_provider(settings)
    logger = logging.getLogger(__name__)

    api_key = secret_value(settings.anthropic_api_key)
    llm = AsyncAnthropic(api_key=api_key) if api_key else None
    agent = OrderAgent(llm, settings.llm_model, orders) if llm else None
    if agent is None:
        logger.warning("ANTHROPIC_API_KEY missing: Ex1 only handles validation/cancellation")
    transcriber = WhisperTranscriber(settings.whisper_model) if settings.whisper_model else None
    if transcriber is not None:
        # load (and download on first run) in the background: startup stays instant
        asyncio.get_running_loop().run_in_executor(None, transcriber.warm_up)
    ex1 = Ex1Assistant(orders, ConversationStore(db), agent, transcriber)

    app.state.settings = settings
    app.state.db = db
    app.state.orders = orders
    app.state.provider = provider
    app.state.ex1 = ex1
    doctor = DoctorRegistry(settings)
    ex2 = PrescriptionRelay(doctor, DeliveryLedger(db))
    app.state.doctor = doctor
    app.state.ex2 = ex2
    app.state.router = build_router(settings, doctor, ex1.handle_message, ex2.handle_message)
    logger.info(
        "WhatsApp provider: %s, LLM: %s, voice: %s",
        provider.name,
        settings.llm_model if agent else "off",
        f"whisper-{settings.whisper_model}" if transcriber else "off",
    )
    yield
    await provider.aclose()
    if llm is not None:
        await llm.close()
    db.dispose()


app = FastAPI(title="Predylics WhatsApp Agents", version=__version__, lifespan=lifespan)
app.include_router(webhook_router)


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok", "version": __version__}
