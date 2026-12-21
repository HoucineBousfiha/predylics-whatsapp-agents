"""Twilio provider: signature, parsing, API calls, and both exercises through the webhook."""

import asyncio
from pathlib import Path
from urllib.parse import parse_qsl, urlencode

import httpx
import pytest
from fastapi.testclient import TestClient

from app.config import BASE_DIR, get_settings
from app.ex1_orders.agent import OrderAgent
from app.whatsapp.base import WhatsAppError
from app.whatsapp.media_links import InvalidMediaLink, MediaLinkSigner
from app.whatsapp.models import MessageType
from app.whatsapp.twilio import TwilioProvider, digits, parse_twilio_form, twilio_signature
from tests.fake_llm import FakeLLM, text, tool

SANDBOX = "14155238886"
PUBLIC = "https://bot.example.com"
TOKEN = "twilio-test-token"
P01 = "212600000001"


# ------------------------------------------------------------------ pure functions


def test_signature_matches_twilio_reference_vector():
    """Same value as Twilio's official SDK (RequestValidator) for its documented example."""
    params = {
        "CallSid": "CA1234567890ABCDE",
        "Caller": "+12349013030",
        "Digits": "1234",
        "From": "+12349013030",
        "To": "+18005551212",
    }
    url = "https://mycompany.com/myapp.php?foo=1&bar=2"
    assert twilio_signature("12345", url, params) == "0/KCTR6DLpKmkAf8muzZqo1nDgQ="


def test_digits():
    assert digits("whatsapp:+212 600-000001") == P01


def form(**fields) -> dict:
    base = {
        "MessageSid": "SM1",
        "From": f"whatsapp:+{P01}",
        "To": f"whatsapp:+{SANDBOX}",
        "ProfileName": "Houcine",
        "NumMedia": "0",
        "Body": "",
    }
    return base | fields


def test_parse_text_voice_and_pdf():
    msg = parse_twilio_form(form(Body="Bonjour"))
    assert (msg.type, msg.text, msg.sender, msg.business_id) == (
        MessageType.TEXT,
        "Bonjour",
        P01,
        SANDBOX,
    )
    voice = parse_twilio_form(
        form(NumMedia="1", MediaUrl0="https://api.twilio.com/m/1", MediaContentType0="audio/ogg")
    )
    assert (voice.type, voice.media_id) == (MessageType.AUDIO, "https://api.twilio.com/m/1")
    pdf = parse_twilio_form(
        form(NumMedia="1", MediaUrl0="https://m/2", MediaContentType0="application/pdf")
    )
    assert (pdf.type, pdf.mime_type, pdf.filename) == (
        MessageType.DOCUMENT,
        "application/pdf",
        "SM1.pdf",
    )
    image = parse_twilio_form(form(NumMedia="1", MediaUrl0="u", MediaContentType0="image/jpeg"))
    assert image.type is MessageType.OTHER


# ------------------------------------------------------------------ signed media links


def test_media_links_are_signed_and_expire(tmp_path):
    pdf = tmp_path / "ordonnance.pdf"
    pdf.write_bytes(b"%PDF-1.4")
    signer = MediaLinkSigner("key", ttl_seconds=60)
    token = signer.sign(pdf, now=1000)
    assert signer.verify(token, now=1030) == pdf.resolve()
    with pytest.raises(InvalidMediaLink, match="expired"):
        signer.verify(token, now=1100)
    with pytest.raises(InvalidMediaLink):
        MediaLinkSigner("other-key").verify(token, now=1030)  # forged elsewhere
    payload, mac = token.split(".")
    with pytest.raises(InvalidMediaLink):
        signer.verify(payload[:-2] + "AA." + mac, now=1030)  # tampered path


# ------------------------------------------------------------------ API calls


class FakeTwilioAPI:
    """Records what we send to api.twilio.com and serves media downloads."""

    def __init__(self):
        self.sent: list[dict] = []
        self.fail = False

    def handler(self, request: httpx.Request) -> httpx.Response:
        assert request.headers["authorization"].startswith("Basic ")
        if request.method == "POST":
            if self.fail:
                return httpx.Response(400, json={"message": "nope"})
            self.sent.append(dict(parse_qsl(request.content.decode())))
            return httpx.Response(201, json={"sid": f"SM{len(self.sent)}"})
        if request.url.path.endswith("/voice"):
            return httpx.Response(200, content=b"OggS", headers={"content-type": "audio/ogg"})
        pdf = (BASE_DIR / "samples" / "bilan-P01.pdf").read_bytes()
        return httpx.Response(200, content=pdf, headers={"content-type": "application/pdf"})

    def client(self) -> httpx.AsyncClient:
        return httpx.AsyncClient(transport=httpx.MockTransport(self.handler))


def make_provider(api: FakeTwilioAPI) -> TwilioProvider:
    return TwilioProvider("AC123", TOKEN, PUBLIC, MediaLinkSigner(TOKEN), client=api.client())


def test_send_text_request_shape():
    api = FakeTwilioAPI()
    sid = asyncio.run(make_provider(api).send_text(SANDBOX, P01, "Salut"))
    assert sid == "SM1"
    assert api.sent == [{"From": f"whatsapp:+{SANDBOX}", "To": f"whatsapp:+{P01}", "Body": "Salut"}]


def test_send_document_uses_a_signed_public_link():
    api = FakeTwilioAPI()
    provider = make_provider(api)
    path = BASE_DIR / "data" / "ordonnances" / "ordonnance-P01.pdf"
    asyncio.run(provider.send_document(SANDBOX, P01, path, caption="Voici"))
    [sent] = api.sent
    assert sent["Body"] == "Voici"
    assert sent["MediaUrl"].startswith(f"{PUBLIC}/media/")
    token = sent["MediaUrl"].rsplit("/", 1)[1]
    assert provider.media_links.verify(token) == path.resolve()


def test_download_media_and_api_errors():
    api = FakeTwilioAPI()
    provider = make_provider(api)
    assert asyncio.run(provider.download_media("https://api.twilio.com/x/voice")) == (
        b"OggS",
        "audio/ogg",
    )
    api.fail = True
    with pytest.raises(WhatsAppError, match="400"):
        asyncio.run(provider.send_text(SANDBOX, P01, "x"))


# ------------------------------------------------------------------ through the webhook


@pytest.fixture
def twilio_app(monkeypatch, tmp_path):
    doctor = tmp_path / "doctor.yaml"
    doctor.write_text(
        (BASE_DIR / "config" / "doctor.example.yaml")
        .read_text(encoding="utf-8")
        .replace('phone_number_id: "000000000000000"', 'phone_number_id: "15550001111"'),
        encoding="utf-8",
    )
    for key, value in {
        "WHATSAPP_PROVIDER": "twilio",
        "TWILIO_ACCOUNT_SID": "AC123",
        "TWILIO_AUTH_TOKEN": TOKEN,
        "PUBLIC_BASE_URL": PUBLIC,
        "EX1_PHONE_NUMBER_ID": SANDBOX,
        "DOCTOR_CONFIG_PATH": str(doctor),
    }.items():
        monkeypatch.setenv(key, value)
    get_settings.cache_clear()
    from app.main import app

    api = FakeTwilioAPI()
    with TestClient(app) as client:
        client.app.state.provider._client = api.client()
        yield client, api


def post(client, fields: dict, url: str = f"{PUBLIC}/webhook", token: str = TOKEN):
    body = urlencode(fields)
    signature = twilio_signature(token, url, fields)
    return client.post(
        "/webhook",
        content=body,
        headers={
            "Content-Type": "application/x-www-form-urlencoded",
            "X-Twilio-Signature": signature,
        },
    )


def test_webhook_answers_twiml_and_rejects_bad_signatures(twilio_app):
    client, api = twilio_app
    ok = post(client, form(Body="Bonjour", MessageSid="SM-A"))
    assert ok.status_code == 200
    assert ok.headers["content-type"].startswith("application/xml")
    assert "<Response>" in ok.text
    assert post(client, form(Body="x"), token="wrong").status_code == 401
    assert post(client, form(Body="x"), url="https://evil.example/webhook").status_code == 401


def test_ex1_spec_scenario_over_twilio(twilio_app):
    client, api = twilio_app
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
            "Je valide le devis 2",
        ]
    ):
        post(client, form(Body=body, MessageSid=f"SM-{i}"))
    post(client, form(Body="Je valide le devis 2", MessageSid="SM-3"))  # Twilio retry: same SID
    bodies = [m["Body"] for m in api.sent]
    assert all(m["From"] == f"whatsapp:+{SANDBOX}" for m in api.sent)
    assert all(m["To"] == f"whatsapp:+{P01}" for m in api.sent)
    assert bodies[0].startswith("Devis 1.")
    assert bodies[1].startswith("Devis 2 • Remplace le devis 1.")
    assert bodies[2].startswith("Votre commande est confirmée !")
    assert "déjà confirmé" in bodies[3]
    assert len(bodies) == 4  # the retried webhook was ignored
    assert state.orders.stock_of("HYD") == 7


def test_ex2_prescription_over_twilio_is_served_by_signed_link(twilio_app):
    client, api = twilio_app
    pdf = form(
        To="whatsapp:+15550001111",
        MessageSid="SM-PDF",
        NumMedia="1",
        MediaUrl0="https://api.twilio.com/2010-04-01/Accounts/AC123/Messages/SM-PDF/Media/ME1",
        MediaContentType0="application/pdf",
    )
    post(client, pdf)
    [sent] = api.sent
    assert sent["To"] == f"whatsapp:+{P01}" and sent["From"] == "whatsapp:+15550001111"
    assert sent["Body"].startswith("Bonjour Houcine, nous avons bien reçu")
    # Twilio then downloads the prescription from our signed link:
    path = sent["MediaUrl"].removeprefix(PUBLIC)
    download = client.get(path)
    assert download.status_code == 200
    expected = BASE_DIR / "data" / "ordonnances" / "ordonnance-P01.pdf"
    assert download.content == Path(expected).read_bytes()
    assert client.get("/media/forged.token").status_code == 404


def test_media_route_is_off_for_other_providers(client):
    assert client.get("/media/anything").status_code == 404


def test_public_url_is_required_for_twilio(monkeypatch):
    from app.config import ConfigError
    from app.whatsapp import build_provider

    monkeypatch.setenv("WHATSAPP_PROVIDER", "twilio")
    monkeypatch.setenv("TWILIO_ACCOUNT_SID", "AC1")
    monkeypatch.setenv("TWILIO_AUTH_TOKEN", "t")
    monkeypatch.setenv("PUBLIC_BASE_URL", "")
    get_settings.cache_clear()
    with pytest.raises(ConfigError, match="PUBLIC_BASE_URL"):
        build_provider(get_settings())


def test_signer_ttl_is_short():
    assert MediaLinkSigner("k").ttl_seconds <= 15 * 60
