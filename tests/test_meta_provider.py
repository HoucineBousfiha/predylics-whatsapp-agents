import asyncio
import json

import httpx
import pytest

from app.whatsapp.base import WhatsAppError
from app.whatsapp.meta import MetaCloudProvider, parse_meta_payload, verify_meta_signature
from app.whatsapp.models import MessageType
from tests.conftest import load_fixture, sign


def make_provider(handler) -> MetaCloudProvider:
    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    return MetaCloudProvider(token="TOKEN", app_secret="secret", api_version="v25.0", client=client)


def run(coro):
    return asyncio.run(coro)


def test_signature_check():
    body = b'{"a":1}'
    assert verify_meta_signature(body, sign(body, "secret"), "secret")
    assert not verify_meta_signature(body, sign(body, "other"), "secret")
    assert not verify_meta_signature(body, None, "secret")
    assert not verify_meta_signature(body, sign(body, "secret"), "")


def test_parse_text_and_status():
    messages, _ = parse_meta_payload(load_fixture("meta_text_message.json"))
    [message] = messages
    assert message.type is MessageType.TEXT
    assert (message.sender, message.text, message.profile_name) == (
        "212600000001",
        "Bonjour",
        "Client Test",
    )
    _, statuses = parse_meta_payload(load_fixture("meta_status_failed.json"))
    assert (statuses[0].status, statuses[0].error_code) == ("failed", 131031)


def test_parse_audio_and_document():
    payload = load_fixture("meta_text_message.json")
    value = payload["entry"][0]["changes"][0]["value"]
    value["messages"] = [
        {"from": "1", "id": "a", "type": "audio", "audio": {"id": "M1", "mime_type": "audio/ogg"}},
        {
            "from": "1",
            "id": "d",
            "type": "document",
            "document": {"id": "M2", "mime_type": "application/pdf", "filename": "bilan.pdf"},
        },
        {"from": "1", "id": "s", "type": "sticker", "sticker": {}},
    ]
    audio, document, other = parse_meta_payload(payload)[0]
    assert (audio.type, audio.media_id) == (MessageType.AUDIO, "M1")
    assert (document.type, document.filename) == (MessageType.DOCUMENT, "bilan.pdf")
    assert other.type is MessageType.OTHER


def test_send_text_request_shape():
    seen = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["url"] = str(request.url)
        seen["auth"] = request.headers["authorization"]
        seen["json"] = json.loads(request.content)
        return httpx.Response(200, json={"messages": [{"id": "wamid.OUT"}]})

    message_id = run(make_provider(handler).send_text("PNID", "212600000001", "Salut"))
    assert message_id == "wamid.OUT"
    assert seen["url"] == "https://graph.facebook.com/v25.0/PNID/messages"
    assert seen["auth"] == "Bearer TOKEN"
    assert seen["json"]["to"] == "212600000001"
    assert seen["json"]["text"]["body"] == "Salut"


def test_send_document_uploads_then_sends(tmp_path):
    pdf = tmp_path / "ordonnance-P01.pdf"
    pdf.write_bytes(b"%PDF-1.4 test")
    calls = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request.url.path)
        if request.url.path.endswith("/media"):
            assert b"ordonnance-P01.pdf" in request.content
            return httpx.Response(200, json={"id": "MEDIA1"})
        body = json.loads(request.content)
        assert body["document"] == {"id": "MEDIA1", "filename": "ordonnance-P01.pdf"}
        return httpx.Response(200, json={"messages": [{"id": "wamid.DOC"}]})

    assert run(make_provider(handler).send_document("PNID", "2126", pdf)) == "wamid.DOC"
    assert calls == ["/v25.0/PNID/media", "/v25.0/PNID/messages"]


def test_download_media_is_two_steps_with_auth():
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.headers["authorization"] == "Bearer TOKEN"
        if request.url.host == "graph.facebook.com":
            return httpx.Response(
                200, json={"url": "https://lookaside.example/file", "mime_type": "audio/ogg"}
            )
        return httpx.Response(200, content=b"OGGDATA")

    assert run(make_provider(handler).download_media("M1")) == (b"OGGDATA", "audio/ogg")


def test_api_error_is_raised_with_details():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(401, json={"error": {"code": 190, "message": "Authentication Error"}})

    with pytest.raises(WhatsAppError, match="190"):
        run(make_provider(handler).send_text("PNID", "1", "x"))
