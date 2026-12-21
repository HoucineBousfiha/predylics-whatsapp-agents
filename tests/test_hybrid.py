"""Hybrid demo mode: simulator (Meta-format, signed) in, real WhatsApp out via Infobip."""

import pytest
from fastapi.testclient import TestClient

from app.config import BASE_DIR, ConfigError, get_settings, validate_startup
from app.ex1_orders.agent import OrderAgent
from app.whatsapp.hybrid import HybridProvider
from tests.conftest import DOCTOR_NUMBER, EX1_NUMBER, document_payload, post_webhook, text_payload
from tests.fake_llm import FakeLLM, text, tool
from tests.test_infobip import BASE, KEY, PUBLIC, SECRET, FakeInfobipAPI

P01 = "212600000001"


@pytest.fixture
def hybrid_app(monkeypatch):
    for key, value in {
        "WHATSAPP_PROVIDER": "hybrid",
        "INFOBIP_API_KEY": KEY,
        "INFOBIP_BASE_URL": BASE,
        "INFOBIP_WEBHOOK_SECRET": SECRET,
        "PUBLIC_BASE_URL": PUBLIC,
    }.items():
        monkeypatch.setenv(key, value)
    get_settings.cache_clear()
    from app.main import app

    api = FakeInfobipAPI()
    with TestClient(app) as client:
        assert isinstance(client.app.state.provider, HybridProvider)
        client.app.state.provider.outbound._client = api.client()
        yield client, api


def test_ex1_reply_goes_to_the_phone_and_to_the_simulator(hybrid_app):
    client, api = hybrid_app
    state = client.app.state
    state.ex1.agent = OrderAgent(
        FakeLLM(tool("create_quote", lines=[{"ref": "STD", "area_m2": 7}]), text("")),
        "fake-model",
        state.orders,
    )
    assert post_webhook(client, text_payload("7 m2 de plaques standard", "H-1")).status_code == 200
    [sent] = api.sent
    assert sent["from"] == EX1_NUMBER and sent["to"] == P01
    assert sent["content"]["text"].startswith("Devis 1.")
    [shown] = client.get("/dev/outbox").json()  # the simulator sees the same reply
    assert shown["body"] == sent["content"]["text"]


def test_ex2_prescription_is_sent_for_real_by_signed_link(hybrid_app):
    client, api = hybrid_app
    post_webhook(
        client, document_payload("samples/bilan-P01.pdf", "H-PDF", business_id=DOCTOR_NUMBER)
    )
    [sent] = api.sent
    assert sent["to"] == P01 and sent["content"]["mediaUrl"].startswith(f"{PUBLIC}/media/")
    download = client.get(sent["content"]["mediaUrl"].removeprefix(PUBLIC))
    assert download.content == (BASE_DIR / "data/ordonnances/ordonnance-P01.pdf").read_bytes()


def test_unsigned_simulator_calls_are_refused(hybrid_app):
    client, api = hybrid_app
    assert post_webhook(client, text_payload("x", "H-2"), signature=None).status_code == 401
    assert api.sent == []


def test_hybrid_is_refused_in_production(monkeypatch):
    monkeypatch.setenv("APP_ENV", "prod")
    monkeypatch.setenv("WHATSAPP_PROVIDER", "hybrid")
    get_settings.cache_clear()
    with pytest.raises(ConfigError, match="local development only"):
        validate_startup(get_settings())
