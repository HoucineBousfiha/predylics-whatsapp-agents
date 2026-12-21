"""Infobip setup check: run on the machine that has the .env (reads the key from it).

    uv run python scripts/infobip_check.py                      # read-only checks
    uv run python scripts/infobip_check.py --simulate-inbound 2126XXXXXXXX
        # also posts an Infobip-format "Bonjour" to OUR webhook through ngrok, as if Infobip
        # forwarded it: proves tunnel + secret + bot + real reply via Infobip (1 trial message).

Read-only checks: API key valid, WhatsApp subscriptions, notification profiles, public URL
reachable. Nothing is printed that contains the API key.
"""

from __future__ import annotations

import argparse
import json
import sys
import uuid
from pathlib import Path

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.config import get_settings, secret_value  # noqa: E402
from app.whatsapp.infobip import normalize_base_url  # noqa: E402


def show(title: str, response: httpx.Response) -> None:
    print(f"\n== {title}: HTTP {response.status_code}")
    try:
        print(json.dumps(response.json(), indent=2, ensure_ascii=False)[:2500])
    except ValueError:
        print(response.text[:500])


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--simulate-inbound", metavar="YOUR_NUMBER", default=None)
    args = parser.parse_args()

    settings = get_settings()
    key = secret_value(settings.infobip_api_key)
    if not key or not settings.infobip_base_url:
        print("INFOBIP_API_KEY / INFOBIP_BASE_URL missing in .env")
        return 1
    base = normalize_base_url(settings.infobip_base_url)
    headers = {"Authorization": f"App {key}", "Accept": "application/json"}
    print(f"Base URL: {base}   key: {key[:6]}…")

    with httpx.Client(timeout=20) as client:
        show(
            "Account balance (is the key valid?)",
            client.get(f"{base}/account/1/balance", headers=headers),
        )
        show(
            "WhatsApp subscriptions",
            client.get(f"{base}/subscriptions/1/subscription/WHATSAPP", headers=headers),
        )
        show(
            "Notification profiles", client.get(f"{base}/subscriptions/1/profiles", headers=headers)
        )

        public = (settings.public_base_url or "").rstrip("/")
        if public:
            try:
                show("Our server through ngrok (/health)", client.get(f"{public}/health"))
            except httpx.HTTPError as exc:
                print(f"\n== Our server through ngrok: UNREACHABLE ({exc})")

        if args.simulate_inbound:
            secret = secret_value(settings.infobip_webhook_secret)
            payload = {
                "results": [
                    {
                        "from": args.simulate_inbound,
                        "to": settings.ex1_phone_number_id,
                        "integrationType": "WHATSAPP",
                        "messageId": f"SIM-{uuid.uuid4().hex}",
                        "message": {"type": "TEXT", "text": "Bonjour"},
                        "contact": {"name": "Test"},
                    }
                ],
                "messageCount": 1,
                "pendingMessageCount": 0,
            }
            response = client.post(f"{public}/webhook", params={"token": secret}, json=payload)
            show("Simulated inbound 'Bonjour' -> our webhook", response)
            print("\nIf HTTP 200: watch the server terminal and your phone for the bot's reply.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
