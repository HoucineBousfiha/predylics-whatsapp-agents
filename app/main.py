"""FastAPI entry point."""

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI

from app import __version__
from app.common.db import Database
from app.config import get_settings, validate_startup
from app.ex1_orders.orders import OrderService
from app.router import build_router
from app.whatsapp import build_provider
from app.whatsapp.webhook import router as webhook_router


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    settings = get_settings()
    logging.basicConfig(
        level=settings.log_level, format="%(asctime)s %(levelname)s %(name)s: %(message)s"
    )
    catalog, doctor = validate_startup(settings)
    db = Database(settings.database_url)
    db.create_all()
    orders = OrderService(db, catalog)
    orders.seed_stock()
    provider = build_provider(settings)

    app.state.settings = settings
    app.state.db = db
    app.state.orders = orders
    app.state.provider = provider
    app.state.router = build_router(settings, doctor)
    logging.getLogger(__name__).info("WhatsApp provider: %s", provider.name)
    yield
    await provider.aclose()
    db.dispose()


app = FastAPI(title="Predylics WhatsApp Agents", version=__version__, lifespan=lifespan)
app.include_router(webhook_router)


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok", "version": __version__}
