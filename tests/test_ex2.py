"""Exercise 2 through the signed webhook: lab result in -> prescription out, safely."""

import os
import threading
import time
from pathlib import Path

import pytest
import yaml

from app.config import BASE_DIR, get_settings
from app.ex2_medical import messages
from app.ex2_medical.pdf_check import UnreadableDocument, patient_ids
from tests.conftest import DOCTOR_NUMBER, EX1_NUMBER, document_payload, post_webhook, text_payload

P01, P02, STRANGER = "212600000001", "212600000002", "212699999999"
BILAN_P01, BILAN_P02 = "samples/bilan-P01.pdf", "samples/bilan-P02.pdf"


def outbox(client, to=None):
    return client.get("/dev/outbox", params={"to": to} if to else None).json()


def documents(replies):
    return [r for r in replies if r["type"] == "document"]


# ------------------------------------------------------------------ PDF reading


def test_patient_id_is_read_from_the_lab_result():
    assert patient_ids((BASE_DIR / BILAN_P01).read_bytes()) == {"P01"}
    assert patient_ids((BASE_DIR / BILAN_P02).read_bytes()) == {"P02"}


def test_garbage_is_not_a_pdf():
    with pytest.raises(UnreadableDocument):
        patient_ids(b"hello")


# ------------------------------------------------------------------ the happy path


def test_p01_sends_their_result_and_receives_their_prescription(client):
    post_webhook(client, document_payload(BILAN_P01, "wamid.EX2-1"))
    [reply] = outbox(client)
    assert reply["to"] == P01  # same conversation, registered number
    assert reply["type"] == "document"
    assert reply["filename"] == "ordonnance-P01.pdf"
    assert reply["body"].startswith("Bonjour Client Test, nous avons bien reçu votre résultat")
    [delivery] = client.app.state.ex2.ledger.deliveries("P01")
    assert delivery.status == "sent" and delivery.trigger_message_id == "wamid.EX2-1"


def test_p02_gets_p02(client):
    post_webhook(client, document_payload(BILAN_P02, "wamid.EX2-2", sender=P02))
    [reply] = outbox(client)
    assert (reply["to"], reply["filename"]) == (P02, "ordonnance-P02.pdf")


# ------------------------------------------------------------------ no duplicates


def test_same_result_twice_sends_the_prescription_once(client):
    post_webhook(client, document_payload(BILAN_P01, "wamid.EX2-A"))
    post_webhook(client, document_payload(BILAN_P01, "wamid.EX2-B"))  # sent again later
    replies = outbox(client)
    assert len(documents(replies)) == 1
    assert replies[-1]["body"].startswith("Votre ordonnance vous a déjà été envoyée le")


def test_same_webhook_delivered_twice_is_processed_once(client):
    payload = document_payload(BILAN_P01, "wamid.EX2-SAME")
    post_webhook(client, payload)
    post_webhook(client, payload)
    assert len(outbox(client)) == 1


def test_simultaneous_results_send_once(client):
    relay, provider = client.app.state.ex2, client.app.state.provider
    from app.whatsapp.meta import parse_meta_payload

    messages_ = [
        parse_meta_payload(document_payload(BILAN_P01, f"wamid.RACE-{i}"))[0][0] for i in range(6)
    ]
    import asyncio

    threads = [
        threading.Thread(target=lambda m=m: asyncio.run(relay.handle_message(m, provider)))
        for m in messages_
    ]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert len(documents(outbox(client))) == 1


# ------------------------------------------------------------------ no wrong recipient


def test_p01_sending_p02_result_gets_nothing(client):
    post_webhook(client, document_payload(BILAN_P02, "wamid.EX2-X"))  # P01 sends P02's file
    replies = outbox(client)
    assert documents(replies) == []
    assert [r["body"] for r in replies] == [messages.MISMATCH]
    assert outbox(client, P02) == []  # and P02 is never contacted


def test_unknown_number_gets_nothing(client):
    post_webhook(client, document_payload(BILAN_P01, "wamid.EX2-U", sender=STRANGER))
    replies = outbox(client)
    assert [(r["to"], r["body"]) for r in replies] == [(STRANGER, messages.UNKNOWN_SENDER)]


def test_document_without_patient_id_gets_nothing(client):
    assert (BASE_DIR / "tests" / "fixtures" / "no_patient_id.pdf").exists()
    post_webhook(client, document_payload("tests/fixtures/no_patient_id.pdf", "wamid.EX2-N"))
    assert [r["body"] for r in outbox(client)] == [messages.UNVERIFIABLE]


# ------------------------------------------------------------------ other inputs


def test_text_message_asks_for_the_pdf_by_name(client):
    post_webhook(client, text_payload("Bonjour docteur", "wamid.EX2-T", business_id=DOCTOR_NUMBER))
    assert [r["body"] for r in outbox(client)] == [messages.send_pdf("Client Test")]
    assert outbox(client) == []
    post_webhook(client, text_payload("Merci", "wamid.EX2-T2", business_id=DOCTOR_NUMBER))
    assert [r["body"] for r in outbox(client)] == [messages.thanks("Client Test", delivered=False)]


def test_texts_after_delivery_are_aware_of_it(client):
    """Seen in the demo: "Mercii" after receiving the prescription asked for the PDF again."""
    post_webhook(client, document_payload("samples/bilan-P01.pdf", "wamid.EX2-D"))
    outbox(client)
    post_webhook(client, text_payload("Mercii", "wamid.EX2-M", business_id=DOCTOR_NUMBER))
    post_webhook(client, text_payload("Merci bcp", "wamid.EX2-M2", business_id=DOCTOR_NUMBER))
    post_webhook(
        client,
        text_payload("Je dois le prendre le matin ?", "wamid.EX2-Q", business_id=DOCTOR_NUMBER),
    )
    replies = [r["body"] for r in outbox(client)]
    assert replies[:2] == [messages.thanks("Client Test", delivered=True)] * 2
    assert replies[2].startswith("Bonjour Client Test, votre ordonnance vous a été envoyée le ")
    assert "contactez directement le cabinet" in replies[2]


def test_non_pdf_file_is_refused(client):
    payload = document_payload(
        "samples/voice/README.md", "wamid.EX2-M", mime="text/markdown", filename="notes.md"
    )
    post_webhook(client, payload)
    assert [r["body"] for r in outbox(client)] == [messages.NOT_PDF]


def test_corrupted_pdf_is_refused(client):
    payload = document_payload("samples/voice/README.md", "wamid.EX2-C", filename="bilan.pdf")
    post_webhook(client, payload)
    assert [r["body"] for r in outbox(client)] == [messages.UNREADABLE]


def test_ex1_number_is_not_handled_by_ex2(client):
    post_webhook(client, document_payload(BILAN_P01, "wamid.EX2-E1", business_id=EX1_NUMBER))
    assert documents(outbox(client)) == []


# ------------------------------------------------------------------ failure & retry


def test_failed_send_is_released_and_retried_on_next_result(client):
    provider = client.app.state.provider
    original = provider.send_document

    async def broken(*args, **kwargs):
        raise RuntimeError("network down")

    provider.send_document = broken
    post_webhook(client, document_payload(BILAN_P01, "wamid.EX2-F1"))
    assert [r["body"] for r in outbox(client)] == [messages.TEMPORARY_ISSUE]
    assert client.app.state.ex2.ledger.deliveries("P01") == []

    provider.send_document = original
    post_webhook(client, document_payload(BILAN_P01, "wamid.EX2-F2"))
    assert len(documents(outbox(client))) == 1


# ------------------------------------------------------------------ the doctor edits doctor.yaml


@pytest.fixture
def doctor_file(tmp_path, monkeypatch):
    """A writable copy of the doctor's config, used by the app."""
    path = tmp_path / "doctor.yaml"
    path.write_text((BASE_DIR / "config" / "doctor.example.yaml").read_text(encoding="utf-8"))
    monkeypatch.setenv("DOCTOR_CONFIG_PATH", str(path))
    get_settings.cache_clear()
    return path


def edit(path: Path, change) -> None:
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    change(data)
    path.write_text(yaml.safe_dump(data, allow_unicode=True), encoding="utf-8")
    future = time.time() + 5  # make sure the modification time changes
    os.utime(path, (future, future))


def test_not_authorised_then_authorised_without_restart(doctor_file, client):
    edit(doctor_file, lambda d: d["patients"][0].update(authorized=False))
    post_webhook(client, document_payload(BILAN_P01, "wamid.AUTH-1"))
    assert [r["body"] for r in outbox(client)] == [messages.NOT_AUTHORIZED]

    edit(doctor_file, lambda d: d["patients"][0].update(authorized=True))
    post_webhook(client, document_payload(BILAN_P01, "wamid.AUTH-2"))
    assert documents(outbox(client))[0]["filename"] == "ordonnance-P01.pdf"


def test_new_prescription_version_is_sent_again(doctor_file, client):
    post_webhook(client, document_payload(BILAN_P01, "wamid.V1"))
    edit(
        doctor_file,
        lambda d: d["patients"][0].update(prescription="data/ordonnances/ordonnance-P02.pdf"),
    )  # the doctor attaches another file for P01 (new content -> new version)
    post_webhook(client, document_payload(BILAN_P01, "wamid.V2"))
    assert len(documents(outbox(client))) == 2


def test_doctor_number_can_change_without_restart(doctor_file, client):
    edit(doctor_file, lambda d: d["doctor"].update(phone_number_id="555000"))
    post_webhook(client, document_payload(BILAN_P01, "wamid.NUM-OLD"))  # old number: ignored
    assert outbox(client) == []
    post_webhook(client, document_payload(BILAN_P01, "wamid.NUM-NEW", business_id="555000"))
    assert len(documents(outbox(client))) == 1


def test_invalid_edit_keeps_previous_config(doctor_file, client):
    edit(doctor_file, lambda d: d["patients"][0].update(whatsapp="not-a-number"))
    post_webhook(client, document_payload(BILAN_P01, "wamid.BAD"))
    assert len(documents(outbox(client))) == 1  # previous valid config still used
