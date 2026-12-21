import copy

from app.ex1_orders.agent import OrderAgent
from app.ex1_orders.handler import AI_DISABLED
from app.ex2_medical.messages import send_pdf
from tests.conftest import DOCTOR_NUMBER, VERIFY_TOKEN, load_fixture, post_webhook, text_payload
from tests.fake_llm import FakeLLM, text, tool


def outbox(client, to=None):
    return client.get("/dev/outbox", params={"to": to} if to else None).json()


# ---------------------------------------------------------------- verification handshake


def test_verify_handshake_returns_challenge(client):
    params = {"hub.mode": "subscribe", "hub.verify_token": VERIFY_TOKEN, "hub.challenge": "42"}
    response = client.get("/webhook", params=params)
    assert response.status_code == 200
    assert response.text == "42"


def test_verify_handshake_rejects_wrong_token(client):
    params = {"hub.mode": "subscribe", "hub.verify_token": "nope", "hub.challenge": "42"}
    assert client.get("/webhook", params=params).status_code == 403


# ---------------------------------------------------------------- signature


def test_missing_signature_is_rejected(client):
    response = post_webhook(client, load_fixture("meta_text_message.json"), signature=None)
    assert response.status_code == 401
    assert outbox(client) == []


def test_wrong_signature_is_rejected(client):
    response = post_webhook(client, load_fixture("meta_text_message.json"), signature="sha256=00")
    assert response.status_code == 401


# ---------------------------------------------------------------- routing & idempotency


def test_text_message_to_piolet_gets_a_reply(client):
    response = post_webhook(client, load_fixture("meta_text_message.json"))
    assert response.json() == {"status": "ok", "accepted": 1}
    replies = outbox(client, "212600000001")
    assert [r["body"] for r in replies] == [AI_DISABLED]  # no API key in unit tests


def test_spec_scenario_through_the_webhook(client):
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
        post_webhook(client, text_payload(body, f"wamid.SCENARIO-{i}"))
    bodies = [r["body"] for r in outbox(client, "212600000001")]
    assert bodies[0].startswith("Devis 1.")
    assert bodies[1].startswith("Devis 2 • Remplace le devis 1.")
    assert bodies[2].startswith("Votre commande est confirmée !")
    assert state.orders.stock_of("HYD") == 7


def test_same_webhook_twice_is_processed_once(client):
    payload = load_fixture("meta_text_message.json")
    assert post_webhook(client, payload).json()["accepted"] == 1
    assert post_webhook(client, payload).json()["accepted"] == 0
    assert len(outbox(client)) == 1


def test_delivery_status_events_are_not_messages(client):
    response = post_webhook(client, load_fixture("meta_status_failed.json"))
    assert response.json() == {"status": "ok", "accepted": 0}
    assert outbox(client) == []


def test_message_to_doctor_number_goes_to_ex2(client):
    payload = load_fixture("meta_text_message.json")
    payload["entry"][0]["changes"][0]["value"]["metadata"]["phone_number_id"] = DOCTOR_NUMBER
    post_webhook(client, payload)
    assert outbox(client)[0]["body"] == send_pdf(
        "Client Test"
    )  # a registered patient wrote text, not a PDF


def test_unknown_business_number_is_ignored(client):
    payload = copy.deepcopy(load_fixture("meta_text_message.json"))
    payload["entry"][0]["changes"][0]["value"]["metadata"]["phone_number_id"] = "999"
    assert post_webhook(client, payload).json()["accepted"] == 1
    assert outbox(client) == []


def test_invalid_json_is_rejected(client):
    from tests.conftest import sign

    body = b"not json"
    response = client.post("/webhook", content=body, headers={"X-Hub-Signature-256": sign(body)})
    assert response.status_code == 400


class _FakeTranscriber:
    def __init__(self):
        self.received = []

    async def transcribe(self, audio, mime_type):
        self.received.append((audio[:4], mime_type))
        return "Il me faut sept mètres carrés de plaques standard"


def test_voice_note_through_the_webhook(client):
    state = client.app.state
    state.ex1.transcriber = transcriber = _FakeTranscriber()
    state.ex1.agent = OrderAgent(
        FakeLLM(tool("create_quote", lines=[{"ref": "STD", "area_m2": 7}]), text("")),
        "fake-model",
        state.orders,
    )
    payload = load_fixture("meta_text_message.json")
    message = payload["entry"][0]["changes"][0]["value"]["messages"][0]
    message.pop("text")
    message.update(
        {
            "id": "wamid.VOICE-1",
            "type": "audio",
            "audio": {
                "id": "local:tests/fixtures/voice_note_tone.ogg",
                "mime_type": "audio/ogg; codecs=opus",
                "voice": True,
            },
        }
    )
    post_webhook(client, payload)
    [reply] = outbox(client, "212600000001")
    assert transcriber.received == [(b"OggS", "audio/ogg")]
    assert reply["body"].startswith("🎙️ J'ai compris : « Il me faut sept mètres carrés")
    assert "Devis 1." in reply["body"]
