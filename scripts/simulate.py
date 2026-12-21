"""Local WhatsApp simulator: chat with the bot from your terminal.

1. In .env set WHATSAPP_PROVIDER=console (replies shown here only) or hybrid (replies ALSO
   delivered for real on WhatsApp via Infobip: use --sender <your WhatsApp number>), then:
       uv run uvicorn app.main:app --reload
2. In another terminal:
       uv run python scripts/simulate.py             # you are a PIOLET client (Ex1)
       uv run python scripts/simulate.py --doctor    # you are a patient writing to the doctor (Ex2)

Commands inside the simulator:
    /pdf samples/bilan-P01.pdf   send a PDF (path inside the project)
    /audio path/to/note.ogg      send a voice note (path inside the project)
    /quit
Each message is sent as a real Meta-format webhook, signed with WHATSAPP_APP_SECRET.
"""

from __future__ import annotations

import argparse
import hashlib
import hmac
import json
import sys
import time
import uuid
from pathlib import Path

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.config import get_settings, load_doctor_config, secret_value  # noqa: E402


def build_payload(business_id: str, sender: str, name: str, text: str) -> dict:
    message: dict = {
        "from": sender,
        "id": f"wamid.SIM{uuid.uuid4().hex}",
        "timestamp": str(int(time.time())),
    }
    if text.startswith("/pdf "):
        path = text.removeprefix("/pdf ").strip()
        message |= {
            "type": "document",
            "document": {
                "id": f"local:{path}",
                "mime_type": "application/pdf",
                "filename": Path(path).name,
            },
        }
    elif text.startswith("/audio "):
        path = text.removeprefix("/audio ").strip()
        message |= {
            "type": "audio",
            "audio": {"id": f"local:{path}", "mime_type": "audio/ogg; codecs=opus"},
        }
    else:
        message |= {"type": "text", "text": {"body": text}}
    return {
        "object": "whatsapp_business_account",
        "entry": [
            {
                "id": "SIMULATOR",
                "changes": [
                    {
                        "field": "messages",
                        "value": {
                            "messaging_product": "whatsapp",
                            "metadata": {
                                "display_phone_number": "SIM",
                                "phone_number_id": business_id,
                            },
                            "contacts": [{"profile": {"name": name}, "wa_id": sender}],
                            "messages": [message],
                        },
                    }
                ],
            }
        ],
    }


def main() -> None:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawTextHelpFormatter
    )
    parser.add_argument("--doctor", action="store_true", help="write to the doctor's number (Ex2)")
    parser.add_argument("--sender", default="212600000001", help="your simulated WhatsApp number")
    parser.add_argument("--name", default="Client Test")
    parser.add_argument("--url", default="http://127.0.0.1:8000")
    parser.add_argument("--wait", type=float, default=20.0, help="max seconds to wait for a reply")
    args = parser.parse_args()

    settings = get_settings()
    business_id = (
        load_doctor_config(settings).doctor.phone_number_id
        if args.doctor
        else settings.ex1_phone_number_id
    )
    if not business_id:
        sys.exit("EX1_PHONE_NUMBER_ID is empty in .env")
    secret = secret_value(settings.whatsapp_app_secret)
    target = "doctor (Ex2)" if args.doctor else "PIOLET (Ex1)"
    print(f"Simulator: you are {args.sender} writing to {target}. /quit to exit.\n")

    with httpx.Client(base_url=args.url, timeout=30) as client:
        check_server(client, args.url)
        while True:
            try:
                text = input("you > ").strip()
            except (EOFError, KeyboardInterrupt):
                break
            if not text:
                continue
            if text == "/quit":
                break
            body = json.dumps(build_payload(business_id, args.sender, args.name, text)).encode()
            headers = {"Content-Type": "application/json"}
            if secret:
                digest = hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()
                headers["X-Hub-Signature-256"] = f"sha256={digest}"
            client.post("/webhook", content=body, headers=headers).raise_for_status()
            wait_for_replies(client, args.sender, args.wait)


def check_server(client: httpx.Client, url: str) -> None:
    """Fail with a clear message instead of a traceback."""
    try:
        response = client.get("/dev/outbox", timeout=10)  # also clears old replies
    except httpx.ConnectError:
        sys.exit(
            f"No server at {url}. Start it first:\n"
            "  WHATSAPP_PROVIDER=console uv run uvicorn app.main:app --reload"
        )
    except httpx.TimeoutException:
        sys.exit(
            f"The server at {url} accepted the connection but did not answer in 10 s.\n"
            "It may still be starting (first start downloads the voice model): check its logs."
        )
    if response.status_code == 404:
        sys.exit(
            "The server is not in console/hybrid mode. Set WHATSAPP_PROVIDER=console or hybrid."
        )
    response.raise_for_status()


def wait_for_replies(client: httpx.Client, sender: str, max_wait: float) -> None:
    deadline, last_reply = time.monotonic() + max_wait, None
    while time.monotonic() < deadline:
        for reply in client.get("/dev/outbox", params={"to": sender}).json():
            last_reply = time.monotonic()
            if reply["type"] == "document":
                print(f"bot > [PDF {reply['filename']}] {reply['body'] or ''}")
            else:
                print(f"bot > {reply['body']}")
        if last_reply and time.monotonic() - last_reply > 1.0:
            return
        time.sleep(0.3)
    if not last_reply:
        print("bot > (no reply - check the server logs)")


if __name__ == "__main__":
    main()
