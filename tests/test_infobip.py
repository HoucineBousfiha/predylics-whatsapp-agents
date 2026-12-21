"""Infobip provider: webhook auth, parsing, API calls, and both exercises through the webhook.

Payload field names follow Infobip's published webhook models (WhatsAppWebhookInbound*)."""

import asyncio
import base64
import json
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient

from app.config import BASE_DIR, ConfigError, get_settings
from app.ex1_orders.agent import OrderAgent
from app.whatsapp.base import WhatsAppError
from app.whatsapp.infobip import InfobipProvider, normalize_base_url, parse_infobip_result
from app.whatsapp.media_links import MediaLinkSigner
from app.whatsapp.models import DeliveryStatus, MessageType
from tests.fake_llm import FakeLLM, text, tool

SENDER = "447860088970"  # Infobip shared test sender
BASE = "https://xyz123.api.infobip.com"
PUBLIC = "https://bot.example.com"
KEY = "infobip-test-key"
SECRET = "hook-secret"
P01 = "212600000001"


def inbound(message: dict, message_id: str = "ABEGI1", to: str = SENDER, frm: str = P01) -> dict:
    return {
        "results": [
            {
                "from": frm,
                "to": to,
                "integrationType": "WHATSAPP",
                "receivedAt": "2026-12-21T19:40:00.000+0000",
                "messageId": message_id,
                "message": message,
                "contact": {"name": "Houcine"},
                "price": {"pricePerMessage": 0, "currency": "EUR"},
            }
        ],
        "messageCount": 1,
        "pendingMessageCount": 0,
    }


def media_url(media_id: str) -> str:
    return f"{BASE}/whatsapp/1/senders/{SENDER}/media/{media_id}"


# ------------------------------------------------------------------ pure functions


def test_parse_text_voice_document():
    text_msg = parse_infobip_result(inbound({"type": "TEXT", "text": "Bonjour"})["results"][0])
    assert (text_msg.type, text_msg.text, text_msg.sender, text_msg.business_id) == (
        MessageType.TEXT,
        "Bonjour",
        P01,
        SENDER,
    )
    assert text_msg.profile_name == "Houcine" and text_msg.message_id == "ABEGI1"
    voice = parse_infobip_result(inbound({"type": "VOICE", "url": media_url("v1")})["results"][0])
    assert voice.type is MessageType.AUDIO and voice.media_id == media_url("v1")
    doc = parse_infobip_result(
        inbound({"type": "DOCUMENT", "url": media_url("d1"), "caption": "bilan"})["results"][0]
    )
    assert doc.type is MessageType.DOCUMENT and doc.text == "bilan"
    image = parse_infobip_result(inbound({"type": "IMAGE", "url": media_url("i")})["results"][0])
    assert image.type is MessageType.OTHER and image.media_id is None


def test_parse_delivery_reports_and_ignore_seen_reports():
    failed = parse_infobip_result(
        {
            "messageId": "m1",
            "from": SENDER,
            "to": P01,
            "status": {"groupName": "UNDELIVERABLE", "name": "UNDELIVERABLE_NOT_DELIVERED"},
            "error": {"id": 7, "description": "Not a verified number"},
        }
    )
    assert isinstance(failed, DeliveryStatus)
    assert (failed.status, failed.error_code, failed.recipient) == ("failed", 7, P01)
    ok = parse_infobip_result(
        {"messageId": "m2", "to": P01, "status": {"groupName": "DELIVERED"}, "error": {"id": 0}}
    )
    assert ok.status == "delivered" and ok.error_code is None
    assert parse_infobip_result({"messageId": "m3", "seenAt": "2026-12-21"}) is None


def test_normalize_base_url():
    assert normalize_base_url("xyz123.api.infobip.com/") == BASE
    assert normalize_base_url(BASE) == BASE


# ------------------------------------------------------------------ API calls


class FakeInfobipAPI:
    """Records what we send to the Infobip API and serves media downloads."""

    def __init__(self):
        self.sent: list[dict] = []
        self.paths: list[str] = []
        self.read: list[str] = []
        self.fail = False

    def handler(self, request: httpx.Request) -> httpx.Response:
        assert request.headers["authorization"] == f"App {KEY}"
        path = request.url.path
        if path.endswith("/read"):
            self.read.append(path)
            return httpx.Response(200, json={})
        if request.method == "POST":
            if self.fail:
                return httpx.Response(401, json={"requestError": {"serviceException": {}}})
            self.sent.append(json.loads(request.content))
            self.paths.append(path)
            return httpx.Response(
                200,
                json={
                    "to": "x",
                    "messageId": f"ib-{len(self.sent)}",
                    "status": {"groupName": "PENDING", "name": "PENDING_ENROUTE"},
                },
            )
        if path.endswith("/v1"):
            return httpx.Response(200, content=b"OggS", headers={"content-type": "audio/ogg"})
        pdf_name = "bilan-P02.pdf" if path.endswith("/p02") else "bilan-P01.pdf"
        pdf = (BASE_DIR / "samples" / pdf_name).read_bytes()
        return httpx.Response(200, content=pdf, headers={"content-type": "application/pdf"})

    def client(self) -> httpx.AsyncClient:
        return httpx.AsyncClient(transport=httpx.MockTransport(self.handler))


def make_provider(api: FakeInfobipAPI) -> InfobipProvider:
    return InfobipProvider(KEY, BASE, SECRET, PUBLIC, MediaLinkSigner(KEY), client=api.client())


def test_send_text_and_document_request_shape():
    api = FakeInfobipAPI()
    provider = make_provider(api)
    assert asyncio.run(provider.send_text(SENDER, P01, "Salut")) == "ib-1"
    path = BASE_DIR / "data" / "ordonnances" / "ordonnance-P01.pdf"
    asyncio.run(provider.send_document(SENDER, P01, path, caption="Voici"))
    assert api.paths == ["/whatsapp/1/message/text", "/whatsapp/1/message/document"]
    assert api.sent[0] == {"from": SENDER, "to": P01, "content": {"text": "Salut"}}
    doc = api.sent[1]["content"]
    assert doc["caption"] == "Voici" and doc["filename"] == "ordonnance-P01.pdf"
    assert doc["mediaUrl"].startswith(f"{PUBLIC}/media/")
    assert provider.media_links.verify(doc["mediaUrl"].rsplit("/", 1)[1]) == path.resolve()


def test_download_media_only_from_the_infobip_host_and_api_errors():
    api = FakeInfobipAPI()
    provider = make_provider(api)
    assert asyncio.run(provider.download_media(media_url("v1"))) == (b"OggS", "audio/ogg")
    with pytest.raises(WhatsAppError, match="base URL"):  # the API key never leaves Infobip
        asyncio.run(provider.download_media("https://evil.example/media/v1"))
    api.fail = True
    with pytest.raises(WhatsAppError, match="401"):
        asyncio.run(provider.send_text(SENDER, P01, "x"))


def test_webhook_secret_by_query_token_or_basic_auth():
    provider = make_provider(FakeInfobipAPI())
    url = f"{PUBLIC}/webhook"
    assert provider.verify_signature(b"{}", {}, f"{url}?token={SECRET}")
    basic = "Basic " + base64.b64encode(f"infobip:{SECRET}".encode()).decode()
    assert provider.verify_signature(b"{}", {"authorization": basic}, url)
    assert not provider.verify_signature(b"{}", {}, url)
    assert not provider.verify_signature(b"{}", {}, f"{url}?token=wrong")
    bad = "Basic " + base64.b64encode(b"infobip:wrong").decode()
    assert not provider.verify_signature(b"{}", {"authorization": bad}, url)
    assert not provider.verify_signature(b"{}", {"authorization": "Basic !!!"}, url)


# ------------------------------------------------------------------ through the webhook


@pytest.fixture
def infobip_app(monkeypatch, tmp_path):
    doctor = tmp_path / "doctor.yaml"
    doctor.write_text(
        (BASE_DIR / "config" / "doctor.example.yaml")
        .read_text(encoding="utf-8")
        .replace('phone_number_id: "000000000000000"', 'phone_number_id: "447860000002"'),
        encoding="utf-8",
    )
    for key, value in {
        "WHATSAPP_PROVIDER": "infobip",
        "INFOBIP_API_KEY": KEY,
        "INFOBIP_BASE_URL": BASE,
        "INFOBIP_WEBHOOK_SECRET": SECRET,
        "PUBLIC_BASE_URL": PUBLIC,
        "EX1_PHONE_NUMBER_ID": SENDER,
        "DOCTOR_CONFIG_PATH": str(doctor),
    }.items():
        monkeypatch.setenv(key, value)
    get_settings.cache_clear()
    from app.main import app

    api = FakeInfobipAPI()
    with TestClient(app) as client:
        client.app.state.provider._client = api.client()
        yield client, api


def post(client, payload: dict, token: str = SECRET):
    return client.post(f"/webhook?token={token}", json=payload)


def test_webhook_auth(infobip_app):
    client, api = infobip_app
    assert post(client, inbound({"type": "TEXT", "text": "x"}), token="wrong").status_code == 401
    assert client.post("/webhook", json={"results": []}).status_code == 401
    ok = post(client, {"results": [{"messageId": "m", "status": {"groupName": "DELIVERED"}}]})
    assert ok.status_code == 200 and api.sent == []


def test_ex1_spec_scenario_over_infobip(infobip_app):
    client, api = infobip_app
    state = client.app.state
    state.ex1.agent = OrderAgent(
        FakeLLM(
            tool("create_quote", lines=[{"ref": "STD", "area_m2": 7}]),
            text(""),
            tool("create_quote", lines=[{"ref": "HYD", "pieces": 5}]),
            text(""),
        ),
        "fake-model",
        state.orders,
    )
    for i, body in enumerate(
        [
            "Il me faut sept mètres carrés de plaques standard",
            "Non, finalement cinq plaques hydrofuges grand format",
            "Je valide le devis 2",
        ]
    ):
        assert post(client, inbound({"type": "TEXT", "text": body}, f"IB-{i}")).status_code == 200
    post(client, inbound({"type": "TEXT", "text": "Je valide le devis 2"}, "IB-2"))  # retry
    bodies = [m["content"]["text"] for m in api.sent]
    assert all(m["from"] == SENDER and m["to"] == P01 for m in api.sent)
    assert bodies[0].startswith("Devis 1.")
    assert bodies[1].startswith("Devis 2 • Remplace le devis 1.")
    assert bodies[2].startswith("Votre commande est confirmée !")
    assert len(bodies) == 3  # the retried webhook was ignored
    assert state.orders.stock_of("HYD") == 7
    assert len(api.read) == 3  # blue ticks, once per new message


def test_ex2_prescription_over_infobip(infobip_app):
    client, api = infobip_app
    doc = {"type": "DOCUMENT", "url": media_url("p01")}  # Infobip sends no filename/mime
    post(client, inbound(doc, "IB-PDF", to="447860000002"))
    [sent] = api.sent
    assert sent["to"] == P01 and sent["from"] == "447860000002"
    assert sent["content"]["caption"].startswith("Bonjour Houcine, nous avons bien reçu")
    download = client.get(sent["content"]["mediaUrl"].removeprefix(PUBLIC))
    assert download.status_code == 200
    expected = BASE_DIR / "data" / "ordonnances" / "ordonnance-P01.pdf"
    assert download.content == Path(expected).read_bytes()
    # Same PDF again: no duplicate. Another patient's PDF from P01: refused.
    post(client, inbound(doc, "IB-PDF-2", to="447860000002"))
    post(client, inbound({"type": "DOCUMENT", "url": media_url("p02")}, "IB-X", to="447860000002"))
    assert [m["content"].get("mediaUrl") is None for m in api.sent] == [False, True, True]


def test_infobip_settings_are_required(monkeypatch):
    from app.whatsapp import build_provider

    monkeypatch.setenv("WHATSAPP_PROVIDER", "infobip")
    monkeypatch.setenv("INFOBIP_API_KEY", KEY)
    monkeypatch.setenv("INFOBIP_BASE_URL", BASE)
    monkeypatch.setenv("INFOBIP_WEBHOOK_SECRET", "")
    monkeypatch.setenv("PUBLIC_BASE_URL", PUBLIC)
    get_settings.cache_clear()
    assert "INFOBIP_WEBHOOK_SECRET" in get_settings().missing_settings()
    with pytest.raises(ConfigError, match="INFOBIP_WEBHOOK_SECRET"):
        build_provider(get_settings())
