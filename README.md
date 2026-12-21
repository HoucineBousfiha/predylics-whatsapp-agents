# Predylics — WhatsApp Agents

Technical test — *Software Engineer & Agentic AI Engineer*.

| Exercise | What it does | Code |
|---|---|---|
| **1 — PIOLET** | AI assistant that takes building-material orders on WhatsApp (text & voice): understands, asks when ambiguous, computes quantities, checks stock, sends versioned quotes, reserves stock on confirmation. | `app/ex1_orders/` |
| **2 — Doctor** | Receives a lab-result PDF on WhatsApp, identifies the patient, returns the prescription pre-authorised by the doctor — no duplicates, no wrong recipient. | `app/ex2_medical/` |

> 🚧 Work in progress — see [`PLAN.md`](PLAN.md) for the step-by-step plan and progress.
> The full README (deliverables map, tested commands vs proposed steps) comes in Phase 11.

## Quick start (local)

Requirements: [uv](https://docs.astral.sh/uv/) (installs Python 3.12 automatically).

```bash
uv sync                                          # install dependencies
cp .env.example .env                             # then fill in your values
cp config/doctor.example.yaml config/doctor.yaml # then put real patient numbers
uv run pytest                                    # run the tests
uv run uvicorn app.main:app --reload             # http://127.0.0.1:8000/health
```

## Local WhatsApp simulator (no Meta account needed)

The `console` provider records the bot's replies instead of sending them, and
`scripts/simulate.py` sends real Meta-format webhooks (signed with `WHATSAPP_APP_SECRET`).

```bash
# terminal 1 - server in console mode
WHATSAPP_PROVIDER=console uv run uvicorn app.main:app --reload

# terminal 2 - you are the customer
uv run python scripts/simulate.py             # chat with PIOLET (Ex1)
uv run python scripts/simulate.py --doctor    # write to the doctor (Ex2)
#   inside: type text, or /pdf samples/bilan-P01.pdf, or /quit
```

## Real WhatsApp (Meta Cloud API)

```bash
uv run uvicorn app.main:app --reload     # WHATSAPP_PROVIDER=meta in .env
ngrok http 8000                           # public HTTPS URL
```
In Meta *WhatsApp > Configuration*: Callback URL `https://<ngrok-id>.ngrok-free.app/webhook`,
Verify token = `WHATSAPP_VERIFY_TOKEN`, subscribe to the `messages` field.

## Configuration without code

| What | Where |
|---|---|
| Secrets, WhatsApp provider, PIOLET number, LLM model | `.env` (template: `.env.example`) |
| PIOLET catalogue: products, prices, stock | `config/catalog.yaml` |
| Doctor's number, patients, prescriptions, authorisation | `config/doctor.yaml` (template: `config/doctor.example.yaml`) |
