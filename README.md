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

## Configuration without code

| What | Where |
|---|---|
| Secrets, WhatsApp provider, PIOLET number, LLM model | `.env` (template: `.env.example`) |
| PIOLET catalogue: products, prices, stock | `config/catalog.yaml` |
| Doctor's number, patients, prescriptions, authorisation | `config/doctor.yaml` (template: `config/doctor.example.yaml`) |
