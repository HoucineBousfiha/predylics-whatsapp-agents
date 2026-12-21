import copy

from tests.conftest import DOCTOR_NUMBER, VERIFY_TOKEN, load_fixture, post_webhook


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


def test_text_message_to_piolet_gets_an_echo(client):
    response = post_webhook(client, load_fixture("meta_text_message.json"))
    assert response.json() == {"status": "ok", "accepted": 1}
    replies = outbox(client, "212600000001")
    assert len(replies) == 1
    assert replies[0]["body"].startswith("PIOLET")
    assert "Bonjour" in replies[0]["body"]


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
    assert outbox(client)[0]["body"].startswith("Cabinet medical")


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
