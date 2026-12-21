import hashlib
import hmac
import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.config import get_settings

FIXTURES = Path(__file__).parent / "fixtures"
APP_SECRET = "test-app-secret"
VERIFY_TOKEN = "test-verify-token"
EX1_NUMBER = "111111111111111"  # PIOLET business number in tests
DOCTOR_NUMBER = "000000000000000"  # from config/doctor.example.yaml


@pytest.fixture(autouse=True)
def test_settings(monkeypatch: pytest.MonkeyPatch, tmp_path: Path):
    """Tests never depend on a developer's local .env, doctor.yaml or database."""
    env = {
        "APP_ENV": "test",
        "CATALOG_PATH": "config/catalog.yaml",
        "DOCTOR_CONFIG_PATH": "config/doctor.example.yaml",
        "DATABASE_URL": f"sqlite:///{tmp_path}/test.db",
        "WHATSAPP_PROVIDER": "console",
        "WHATSAPP_APP_SECRET": APP_SECRET,
        "WHATSAPP_VERIFY_TOKEN": VERIFY_TOKEN,
        "EX1_PHONE_NUMBER_ID": EX1_NUMBER,
        "ANTHROPIC_API_KEY": "",  # unit tests never call the real API (see test_ex1_live.py)
        "WHISPER_MODEL": "",  # no model download in unit tests
        "TWILIO_ACCOUNT_SID": "",
        "TWILIO_AUTH_TOKEN": "",
        "PUBLIC_BASE_URL": "",
        "INFOBIP_API_KEY": "",
        "INFOBIP_BASE_URL": "",
        "INFOBIP_WEBHOOK_SECRET": "",
    }
    for key, value in env.items():
        monkeypatch.setenv(key, value)
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


@pytest.fixture
def client():
    from app.main import app

    with TestClient(app) as test_client:
        yield test_client


def load_fixture(name: str) -> dict:
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


def sign(body: bytes, secret: str = APP_SECRET) -> str:
    return "sha256=" + hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()


def post_webhook(client: TestClient, payload: dict, signature: str | None = "auto"):
    body = json.dumps(payload).encode()
    headers = {"Content-Type": "application/json"}
    if signature == "auto":
        headers["X-Hub-Signature-256"] = sign(body)
    elif signature is not None:
        headers["X-Hub-Signature-256"] = signature
    return client.post("/webhook", content=body, headers=headers)


def text_payload(
    body: str, message_id: str, sender: str = "212600000001", business_id: str = EX1_NUMBER
) -> dict:
    payload = load_fixture("meta_text_message.json")
    value = payload["entry"][0]["changes"][0]["value"]
    value["metadata"]["phone_number_id"] = business_id
    value["messages"][0].update({"id": message_id, "from": sender, "text": {"body": body}})
    return payload


def document_payload(
    media: str,
    message_id: str,
    sender: str = "212600000001",
    business_id: str = DOCTOR_NUMBER,
    mime: str = "application/pdf",
    filename: str | None = None,
) -> dict:
    """A document message; `media` is a project path served by the console provider."""
    payload = load_fixture("meta_text_message.json")
    value = payload["entry"][0]["changes"][0]["value"]
    value["metadata"]["phone_number_id"] = business_id
    message = value["messages"][0]
    message.pop("text")
    message.update(
        {
            "id": message_id,
            "from": sender,
            "type": "document",
            "document": {
                "id": f"local:{media}",
                "mime_type": mime,
                "filename": filename or media.rsplit("/", 1)[-1],
            },
        }
    )
    value["contacts"][0]["wa_id"] = sender
    return payload
