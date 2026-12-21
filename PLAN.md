# PLAN — Technical Test: Software Engineer & Agentic AI Engineer (Predylics)

> Goal: deliver **both exercises** + Terraform sketch + CI/CD pipeline in **one GitHub repo**,
> with a README that maps every deliverable and separates **tested commands** from **proposed steps**.
>
> Order of work: Phase 0 → 12. Each phase ends with a ✅ milestone. Don't start a phase before
> the previous milestone works.

---

## Progress tracker

| # | Phase | Status |
|---|-------|--------|
| 0 | Decisions, accounts & tools | ✅ done (Meta sending locked → see blocker log) |
| 1 | Repo skeleton & configuration | ✅ done — pushed (`9bc8b88`, `ed461d5`) |
| 2 | WhatsApp foundation (echo bot) | ✅ done — pushed (`4fd47af`); real WhatsApp waits for Meta unlock |
| 3 | Ex1 — Business core (no AI) | ✅ done — pushed (`7ea41d3`) |
| 4 | Ex1 — AI agent (LLM + tools) | ✅ done — 86 tests green + live test with real Claude ✅ |
| 5 | Ex1 — Voice notes | ✅ done — pushed (`c7448b3`) · ⏳ optional: record a voice note for the live test |
| 6 | Ex1 — End-to-end on real WhatsApp + demo | ✅ video recorded (hybrid mode: replies delivered on the real phone via Infobip) |
| 7 | Ex2 — Lab result in → prescription out | ✅ done — 111 tests green, simulator OK |
| 8 | Containerize & deploy on Cloud Run | ✅ image builds & runs (Mac) · deploy = proposed (needs GCP project) |
| 9 | Terraform `infra/main.tf` | ✅ valid (Terraform 1.17.3, google 8.12.0) |
| 10 | CI/CD `.github/workflows/ci.yml` | ✅ green on GitHub (run #1: 2 min 34 s) |
| 11 | README (deliverables map, tested vs proposed) | ✅ written (FR) · demo videos linked (Google Drive) |
| 12 | Final review & submission email | ⏭ next |

---

## Phase 0 — Decisions, accounts & tools

### Decisions
- [x] **Language/stack:** Python 3.12 + FastAPI ✅
- [x] **LLM provider:** Claude (Anthropic API) ✅ — `claude-haiku-5-5` for development, `claude-sonnet-5-5` for the demo (switch via `LLM_MODEL`)
- [x] **Transcription:** faster-whisper, run locally (free, no API key, `language="fr"`) ✅
- [x] **WhatsApp provider:** Meta WhatsApp Cloud API directly ✅
- [x] **Database:** SQLite locally (SQLAlchemy, added in Phase 3) → Cloud SQL / Firestore on GCP (described in Terraform) ✅

### Accounts to create
- [x] **Meta for Developers** account → create an app of type *Business* → add the **WhatsApp** product.
  - [x] In *WhatsApp > API Setup*: note the **test phone number**, **Phone number ID**, **WhatsApp Business Account ID**.
  - [x] Add your personal WhatsApp number as a **recipient** (max 5 with the test number; unlisted numbers get error 131030).
  - [ ] Create a **System User** + **permanent access token** (the temporary one expires after ~24 h).
  - [x] Note the **App Secret** (used to verify webhook signatures).
  - [ ] *Ex1 and Ex2 are two different businesses:* ideally create **two test numbers / apps** (one "PIOLET", one "Cabinet médical").
- [x] **Anthropic API key** — create a dedicated key `predylics-test` (no transcription key needed with faster-whisper).
- [ ] **Google Cloud** project (billing enabled) — for Cloud Run + Terraform.
- [x] **GitHub** repo: `https://github.com/HoucineBousfiha/predylics-whatsapp-agents` (public) ✅

### Local tools
- [x] Python **3.12.16** installed with **uv 0.14.0** (macOS system Python 3.9.6 left untouched), Git 2.54, Docker 29.8 ✅
- [x] `ngrok` 3.39 installed (public HTTPS URL for the webhook) — [ ] check authtoken with `ngrok config check` in Phase 2
- [ ] `gcloud` CLI, `terraform` CLI (needed from Phase 8)

✅ **Milestone:** you can send the `hello_world` template from the Meta dashboard to your phone.
→ **Partially reached:** inbound ✅, outbound blocked by Meta (see blocker log). Not blocking the next phases.

### ⚠️ Blocker log — 2026-12-21
- Inbound works (webhook received "Hello" from +212…).
- Outbound fails: status `failed`, **error 131031 "Business Account locked"** (new portfolio auto-restricted).
- [ ] Check *Business Support Home / Account quality* for Houcine Dev → request review if offered.
- [ ] Complete *Business info* (address, website/page).
- [x] Re-tested 17:07 with fresh token: API accepted (wamid returned) → webhook status `failed` 131031 again.
- [ ] Re-test tomorrow morning (send "Bonjour" first, then command B).
- [ ] Optional: report to Meta developer support (WABA 1494932125507233, error 131031, new test account).
- [ ] **Plan B (if still locked after ~24 h):** Twilio WhatsApp Sandbox.
- Not blocking: Phases 1, 3, 4 are built and tested locally with a simulator.

### Design decision from this blocker
WhatsApp layer = one interface `WhatsAppProvider` (`send_text`, `send_document`, `download_media`, `parse_webhook`)
with implementations `MetaCloudProvider` and `TwilioProvider`, chosen by `WHATSAPP_PROVIDER=meta|twilio` in `.env`,
plus a `ConsoleProvider` for the local simulator (prints outgoing messages instead of sending them).

### 🔐 Security notes
- Secrets live **only** in `.env` (git-ignored). Verified: `.env` and `config/doctor.yaml` absent from `git status`.
- The Meta App Secret and the Anthropic key appeared in chat screenshots → **rotate both after the test** (see Phase 12).
- The Meta access token is temporary (~24 h) → replaced by a System User token in Phase 2.

---

## Phase 1 — Repo skeleton & configuration

### Target structure
```
predylics-whatsapp-agents/
├── app/
│   ├── main.py                 # FastAPI app, mounts routes
│   ├── config.py               # settings from env / YAML (pydantic-settings)
│   ├── router.py               # routes an incoming message to Ex1 or Ex2 by phone_number_id
│   ├── whatsapp/
│   │   ├── base.py             # WhatsAppProvider interface
│   │   ├── meta.py             # Meta Cloud API provider
│   │   ├── twilio.py           # Twilio provider (fallback)
│   │   ├── console.py          # prints messages (local simulator)
│   │   ├── webhook.py          # GET verify + POST receive
│   │   ├── signature.py        # X-Hub-Signature-256 check
│   │   └── models.py           # parsed webhook payloads
│   ├── common/
│   │   ├── db.py               # engine, session, transactions
│   │   └── dedupe.py           # processed message IDs (idempotency)
│   ├── ex1_orders/
│   │   ├── catalog.py          # products, stock, reservations
│   │   ├── pricing.py          # quantity + totals (pure functions)
│   │   ├── quotes.py           # quote versioning, validation, cancel
│   │   ├── tools.py            # LLM tool definitions → call domain functions
│   │   ├── agent.py            # LLM loop with tool calling
│   │   ├── prompts.py          # system prompt (French)
│   │   ├── messages.py         # French message templates (devis, confirmation…)
│   │   └── transcribe.py       # voice note → text
│   └── ex2_medical/
│       ├── registry.py         # doctor config: patients, authorized prescriptions
│       ├── pdf_check.py        # extract text, find "patient ID" in the bilan
│       ├── ledger.py           # sent-prescriptions log (no double sends)
│       └── handler.py          # full flow
├── config/
│   ├── catalog.yaml            # Ex1 catalogue seed (STD / HYD / MINI) — committed
│   ├── doctor.example.yaml     # Ex2 template: doctor number + patients + prescriptions — committed
│   └── doctor.yaml             # real values (git-ignored, copied from the example)
├── data/ordonnances/           # Ex2 PDFs (ordonnance-P01.pdf, ordonnance-P02.pdf)
├── samples/                    # bilan-P01.pdf, bilan-P02.pdf (for tests/demo)
├── scripts/simulate.py         # local WhatsApp simulator (sends signed fake webhooks)
├── tests/
├── infra/main.tf
├── .github/workflows/ci.yml
├── Dockerfile
├── pyproject.toml
├── .env.example
├── README.md
└── PLAN.md
```

### Tasks
- [x] `.gitignore` — excludes `.env`, `config/doctor.yaml`, `.venv/`, caches, `*.db`, Terraform state
- [x] `pyproject.toml` + `uv.lock` — Python ≥ 3.12; deps for this phase only:
  `fastapi uvicorn[standard] pydantic pydantic-settings pyyaml httpx`; dev: `pytest ruff`.
  Later phases add `sqlalchemy` (3), `anthropic` (4), `faster-whisper` (5), `pypdf` (7).
- [x] `.env.example` — every setting documented, **no real values**:
  `APP_ENV, LOG_LEVEL, WHATSAPP_PROVIDER, WHATSAPP_API_VERSION, WHATSAPP_TOKEN, WHATSAPP_APP_SECRET,
  WHATSAPP_VERIFY_TOKEN, EX1_PHONE_NUMBER_ID, TWILIO_ACCOUNT_SID, TWILIO_AUTH_TOKEN, ANTHROPIC_API_KEY,
  LLM_MODEL, WHISPER_MODEL, DATABASE_URL, CATALOG_PATH, DOCTOR_CONFIG_PATH`
  (the doctor's number lives in `config/doctor.yaml`, editable by the doctor).
- [x] `.env` filled locally (5 values) — server logs `config ok`, no "missing settings" warning.
- [x] `app/config.py` — loads + validates `.env` and YAML (pydantic):
  - catalogue: unique refs, prices/surfaces > 0, exact decimals (`Decimal`)
  - doctor config: unique patients & numbers, phone normalisation (`+212 6…` → `2126…`), prescription PDFs must exist
  - **fail fast:** missing file → clear error + hint ("copy doctor.example.yaml…");
    missing secret → fatal in `prod`, warning in `local`
- [x] `config/catalog.yaml` — STD / HYD / MINI; "hydrofuge" alone deliberately **not** an alias (forces a clarifying question)
- [x] `config/doctor.example.yaml` — P01 / P02 with fake numbers, `authorized: true`
- [x] Test PDFs copied: `samples/bilan-P0x.pdf`, `data/ordonnances/ordonnance-P0x.pdf`
- [x] `app/main.py` — FastAPI + startup validation + `GET /health`
- [x] Tests: `test_health.py`, `test_config.py` (catalogue = spec values, duplicates rejected, phone normalisation,
  missing-file hint, prod refuses to start without secrets)
- [x] `README.md` (short version — full one in Phase 11)
- [x] `git init` + first commit on your Mac
- [x] `git push -u origin main`

### Tested commands (for the README)
```bash
uv sync                                          # ✅
cp config/doctor.example.yaml config/doctor.yaml # ✅
uv run pytest                                    # ✅ 9 passed
uv run ruff check . && uv run ruff format --check .   # ✅
uv run uvicorn app.main:app --reload             # ✅ /health → {"status":"ok","version":"0.1.0"}
```

✅ **Milestone:** `uvicorn app.main:app --reload` runs, `/health` returns `ok`, `pytest` runs. → **Reached** (9 tests).

---

## Phase 2 — WhatsApp foundation (echo bot)

- [x] **Provider layer** (`app/whatsapp/`): `base.py` interface · `meta.py` (Cloud API via httpx) ·
  `console.py` (records replies, reads `local:` media for the simulator) · `models.py` (provider-agnostic events).
  Factory `build_provider()` picks one from `WHATSAPP_PROVIDER` (`console` is refused in `prod`).
- [x] **Webhook verification (GET `/webhook`):** returns `hub.challenge` when `hub.verify_token` matches (constant-time compare).
- [x] **Receive (POST `/webhook`):**
  - [x] `X-Hub-Signature-256` = HMAC-SHA256(raw body, App Secret) → 401 if invalid
  - [x] Parses text / audio / document / other + delivery statuses (failed statuses logged with error code, e.g. 131031)
  - [x] **Dedupe** on `message.id` — SQLite table `processed_messages`, primary key = message id
    (the database guarantees one winner even with concurrent retries)
  - [x] Answers **200 fast**; processing runs as a background task (mark as read → route → handler)
- [x] **DB layer** `app/common/db.py` (SQLAlchemy; `sqlite:///./local.db` resolved from the project root).
- [x] **Router** `app/router.py`: `EX1_PHONE_NUMBER_ID` → Ex1, `doctor.phone_number_id` → Ex2, unknown → ignored + warning.
- [x] **Echo handlers** `ex1_orders/handler.py`, `ex2_medical/handler.py` (replaced in Phases 4 and 7).
- [x] **Local simulator** `scripts/simulate.py` (text, `/pdf`, `/audio`, `--doctor`) + `GET /dev/outbox` (console only).
- [x] **Tests (32 green):** handshake ok/ko · missing/wrong signature · echo · same webhook twice → one reply ·
  statuses ignored · Ex2 routing · unknown number ignored · invalid JSON · Meta request shapes (send text,
  upload+send document, 2-step media download, API errors) · console media path-traversal refused.
- [x] **Fixtures** from the real Meta payloads (inbound "Hello" + failed 131031), anonymised.
- [ ] `ngrok config check` + set Callback URL & Verify Token in Meta *WhatsApp > Configuration* (test inbound for real).
- [ ] Permanent Meta token (System User) → replace the temporary one in `.env`.
- [ ] Real WhatsApp echo — **waiting for Meta to unlock sending (131031)**; Twilio provider only if still locked.

### Tested commands (for the README)
```bash
uv run pytest                                              # ✅ 32 passed
WHATSAPP_PROVIDER=console uv run uvicorn app.main:app      # ✅
uv run python scripts/simulate.py                          # ✅ "PIOLET (echo) : …"
uv run python scripts/simulate.py --doctor  → /pdf samples/bilan-P01.pdf   # ✅ routed to Ex2
```

✅ **Milestone:** you write on WhatsApp → bot replies "Echo: …". Sending the same webhook twice only replies once.
→ **Reached with the simulator** (same code path, signed Meta-format webhooks). Real WhatsApp: pending Meta unlock.

---

## Phase 3 — Ex1 Business core (no AI yet)

> Rule: **all numbers come from code**, never from the LLM.

- [x] **Where data lives:** product name / price / surface → `config/catalog.yaml` (editable, read at startup);
  runtime state → database. Stock is seeded from the YAML **only for new products** (live stock is never
  overwritten on restart; delete `local.db` to start the demo over).
- [x] **Tables** (`app/ex1_orders/models.py`): `stock(ref, quantity ≥ 0)` ·
  `quotes(customer, number, status active|replaced|cancelled|confirmed, replaces, total_cents)` unique (customer, number) ·
  `quote_lines` (price snapshot) · `orders(quote_id UNIQUE)` · `reservations`.
- [x] **pricing.py** (pure): `plates_for_area` = ceil (7 m² STD → 3) · integer cents · `format_eur` → `74,00 €`.
- [x] **orders.py — `OrderService`:**
  - `create_quote` — prices lines, checks stock, previous active quote → `replaced`, number = last + 1
    (refused quote ⇒ previous one stays active)
  - `confirm_quote` — one transaction: only `active` quotes; conditional `UPDATE stock … WHERE quantity >= n`
    per line ⇒ **all lines or nothing**; already confirmed ⇒ returns the same order (**idempotent**)
  - `cancel_active_quote`, `active_quote`, `stock_of`
  - typed errors: `InsufficientStock`, `QuoteReplaced`, `QuoteCancelled`, `QuoteNotFound`, `UnknownProduct`, `InvalidQuantity`
- [x] **SQLite concurrency:** `BEGIN IMMEDIATE` so simultaneous confirmations queue instead of failing.
- [x] **messages.py** — French templates; **devis 2 text matches the test's example character for character**;
  "Votre commande est confirmée !"; every error explained (replaced → points to the active quote, stock → available qty).
- [x] **intents.py** — guardrail parsing: `parse_validation` ("je valide le devis 2", "Validé devis n°2", negations refused)
  and `is_cancel` ("Annuler", "j'annule"). Used in Phase 4 so the LLM can never confirm on its own.
- [x] **Tests (40 new, 72 total):**
  - [x] the exact scenario: 7 m² STD → devis 1 (27,60 €) → 5 HYD → devis 2 (74,00 €, exact text) → devis 1 refused → devis 2 confirmed → HYD 12 → 7
  - [x] confirm twice → reserved once · **8 concurrent confirmations → reserved once**
  - [x] stock too low at quote (15 HYD → 12 available) · stock taken between quote and confirmation
  - [x] multi-line all-or-nothing rollback · multi-line message · restart keeps live stock
  - [x] cancel · unknown quote number · numbering per customer · invalid / unknown products
  - [x] pricing edge cases (6 → 2, 6.01 → 3, MINI 1.5 m²) · intents (accents, n°, negations)

✅ **Milestone:** the whole scenario passes as a pytest test, without WhatsApp or LLM. → **Reached** (`test_full_scenario_from_the_spec`).

---

## Phase 4 — Ex1 AI agent (LLM + tools)

**Decision order in `Ex1Assistant.respond()` — cheapest and safest first:**
1. "Je valide le devis N" (`intents.parse_validation`) → **code** confirms + reserves. The LLM is never asked.
2. "Annuler" (`intents.is_cancel`) → **code** cancels.
3. Anything else → Claude with tools. If a quote was created, the reply is the **exact template** (`quote_message`),
   otherwise Claude's short answer (question, stock explanation…).

- [x] **Tools** (`tools.py`) over `OrderService`: `get_catalog` (live stock) · `compute_quantity` (no quote) ·
  `create_quote` · `get_active_quote` · `cancel_quote`. **No confirm tool**, by design.
  Business errors come back to Claude as `is_error` tool results in French (e.g. "12 pièces disponibles").
- [x] **System prompt** (`prompts.py`, French): catalogue, 8 rules (never invent numbers, quote as soon as clear,
  ONE question when ambiguous — "hydrofuge" → HYD or MINI, "non finalement" → full new quote, cannot validate,
  stock alternatives, off-topic) + context: customer name and **active quote**.
- [x] **Agent loop** (`agent.py`): tool rounds capped at 5, token usage logged, client injected (real `AsyncAnthropic` or fake).
- [x] **Memory** (`conversation.py`): last 20 messages per customer in `conversation_messages`.
- [x] **Fallbacks:** no API key → only validate/cancel work · API error → polite retry message · empty answer → clarifying question.
- [x] **Voice hook** ready: audio → `download_media` → transcriber → same flow (transcriber plugged in Phase 5).
- [x] **Tests (14 new, 86 total)** with a scripted fake Claude (`tests/fake_llm.py`): spec scenario (validation bypasses
  the LLM) · ambiguity → question, no quote · history + active quote in the prompt · no confirm tool exposed ·
  stock error forwarded to the model · compute_quantity creates nothing · bad tool args / unknown tool ·
  cancel without the model · API failure · bounded loop · no API key · voice note with/without transcriber ·
  **full scenario through the signed webhook**.
- [x] **Live test with real Claude** (`claude-haiku-5-5`) on the Mac: `uv run pytest -m live -s` → **2 passed in 7.6 s**
  - "7 m² de plaques standard" → Devis 1, 3 pièces, 27,60 €
  - "Non, finalement cinq plaques hydrofuges grand format" → Devis 2 • Remplace le devis 1 … 74,00 € (exact spec text)
  - "Je valide le devis 2" → « Votre commande est confirmée ! » Commande n° 1
  - "Il me faut 4 plaques hydrofuges" → *« Souhaitez-vous des plaques hydrofuges grand format HYD (3 m², 14,80 € la plaque)
    ou compactes MINI (1,5 m², 8,90 € la plaque) ? »* — no quote created
  - (first run failed with 401: API key mis-typed from a screenshot → new key, now OK; live test hardened so an API
    failure can never pass as an answer)
- [ ] Simulator with real Claude: `WHATSAPP_PROVIDER=console uv run uvicorn app.main:app --reload` + `uv run python scripts/simulate.py`.

✅ **Milestone:** in a local CLI/chat simulator, the full 4-step scenario works with the real LLM. → **Reached** (live test).

---

## Phase 5 — Ex1 Voice notes

- [x] **`app/ex1_orders/transcribe.py` — `WhisperTranscriber`** (faster-whisper, local, free, audio never leaves the server):
  - WhatsApp voice notes are **OGG/Opus**: decoded directly by faster-whisper (PyAV) → **no ffmpeg, no conversion**
  - `language="fr"`, `vad_filter=True` (skips silence/noise), **domain vocabulary prompt** (plaques standard, hydrofuges
    grand format, compactes, m², devis, « Je valide le devis 2 »)
  - model `small` (`WHISPER_MODEL`, empty = voice off), int8 on CPU, **loaded once** (thread-safe), **preloaded in the
    background at startup**, transcription in a worker thread (the webhook keeps answering)
  - notes > 2 min refused (CPU protection)
- [x] **Flow:** audio → `download_media` → transcription → **same path as text** (validation / cancel / agent).
- [x] **Transparency:** the reply starts with `🎙️ J'ai compris : « … »` so the customer can correct a misheard word.
- [x] **Failure** (download, decoding, model) → "Je ne peux pas écouter cette note vocale. Pouvez-vous écrire votre demande ?"
- [x] **Bug caught by the tests:** faster-whisper 1.2.1 crashes with PyAV 19 (`metadata_errors` removed) → pinned `av<19`.
- [x] **Tests (6 new, 92 total):** real OGG/Opus fixture (`tests/fixtures/voice_note_tone.ogg`) decoded at 16 kHz ·
  options (fr, VAD, vocabulary) · too-long refused before the model runs · model loaded once under concurrency ·
  warm-up failure doesn't crash · transcript echo · transcriber failure · **voice note through the signed webhook**.
- [x] `samples/voice/` for personal recordings — **git-ignored** (your voice stays off GitHub).
- [ ] **Live voice test** on the Mac: record « Il me faut sept mètres carrés de plaques standard » → `samples/voice/` →
  `uv run pytest -m live -s` (first run downloads the `small` model, ~480 MB).
- [ ] Simulator: `/audio samples/voice/<file>` with the server in console mode.

✅ **Milestone:** voice note "Il me faut sept mètres carrés de plaques standard" → Devis 1.

---

## Phase 6 — Ex1 End-to-end on real WhatsApp + demo

- [ ] Run the full scenario on your phone (text **and** voice).
- [ ] Run all edge cases:
  - [ ] Validate a replaced quote / a non-existing quote / with no quote
  - [ ] Stock too low (e.g. 15 HYD)
  - [ ] Unknown product
  - [ ] "Plutôt 8" (quantity change only)
  - [ ] Ambiguous "plaques hydrofuges"
  - [ ] "Annuler"
  - [ ] Off-topic message
- [ ] **Record a demo video** (screen-record phone + optional terminal logs) — 1–2 min.
- [ ] Write in README how a reviewer can test with **their own number** (add as recipient or provide yours).

✅ **Milestone:** demo video recorded, Ex1 done.

---

### Phase 6b — Twilio provider (backup, built 2026-12-21 — **not used for now**)
**Decision 19:08: keep Meta as the main provider and wait for the unlock (retest tomorrow).**
Twilio stays in the code, disabled by default (`WHATSAPP_PROVIDER=meta`), as a ready fallback.

The test says *"Stack technique : Libre"* and asks for a **real WhatsApp demo with a configurable number** — Meta is not
required. Twilio is an official WhatsApp partner (unofficial libraries like whatsapp-web.js were rejected: against
WhatsApp's terms, risk of ban).
- [x] `app/whatsapp/twilio.py` — `TwilioProvider` behind the same interface (business code unchanged):
  form webhooks · **X-Twilio-Signature HMAC-SHA1** (matches Twilio's official SDK on its reference vector) ·
  `whatsapp:+…` ↔ digits · send text · **send PDF by URL** · download media with account credentials · TwiML ack.
- [x] `app/whatsapp/media_links.py` + `GET /media/<token>` — **signed (HMAC-SHA256), 15-min links** so Twilio can fetch
  prescriptions; nobody else can guess, list or reuse them.
- [x] Interface: `decode_body` (JSON / form), `verify_signature(..., url)`, `acknowledge()`; `PUBLIC_BASE_URL` setting
  (signature URL behind ngrok/Cloud Run + PDF links), required for Twilio.
- [x] **13 new tests (124 total):** signature vector, parsing text/voice/PDF/image, request shapes, signed links
  (expiry, forgery, tampering), Ex1 spec scenario + Twilio retry dedupe through the webhook, Ex2 PDF → prescription
  served by signed link, bad signature / wrong URL → 401.
- Only if Meta stays locked: Twilio account + sandbox `join <code>` → `.env` (`WHATSAPP_PROVIDER=twilio`, SID, token,
  `EX1_PHONE_NUMBER_ID=14155238886`, `PUBLIC_BASE_URL=<ngrok URL>`) → webhook → videos.

### Phase 6c — Infobip provider (**used for the demo**, built 2026-12-21)
Why: Meta stays locked (131031, needs business verification), Twilio has no trial in Morocco. Infobip's free trial
(no card) gives a shared WhatsApp test sender **+44 7860 088970**, 100 messages, 14 days, verified recipients only;
inbound messages from the activated number are mapped to our account.
- [x] Trial active, test message received on the phone, reply sent (opens the 24 h window).
- [x] API key `predylics-demo` created → `.env` (`INFOBIP_API_KEY`, `INFOBIP_BASE_URL`, `INFOBIP_WEBHOOK_SECRET`).
- [x] `app/whatsapp/infobip.py` — `InfobipProvider`: `{"results": [...]}` webhooks (TEXT / VOICE / AUDIO / DOCUMENT,
  delivery reports, seen reports ignored) · webhook secret via `?token=` or Basic auth (constant-time) ·
  `Authorization: App <key>` · send text / **PDF by signed link** · media download only from the Infobip host ·
  mark as read (best effort).
- [x] Ex2: providers that send no filename/MIME (Infobip) → the PDF parser decides after download.
- [x] **10 new tests (134 total).**
- [x] On the Mac: `.env` → `WHATSAPP_PROVIDER=infobip`, `EX1_PHONE_NUMBER_ID=447860088970`, `PUBLIC_BASE_URL=<ngrok>`.
- [x] Portal: subscription `predylics-whatsapp-inbound` (INBOUND_MESSAGE) → profile `predylics-ngrok-2`; number keyword
  `BOUSFIHAHOUCINE9` → Apply subscription. Verified by API with `scripts/infobip_check.py`.
- [x] **Proven end to end (22:05):** Infobip-format webhook through ngrok → secret check → Claude → reply delivered on
  the real phone via Infobip (`/whatsapp/1/message/text` 200).
- ⛔ **Blocker:** Infobip's inbound log is empty — the shared trial number never assigns my WhatsApp messages to my
  account (plain text, username, or keyword-prefixed), so nothing is forwarded. Not fixable on our side.
- [ ] Real run Ex1 (text + voice) → **video 1**. Then `doctor.yaml`: doctor `phone_number_id: "447860088970"`, P01 = my
  number → real run Ex2 → **video 2**. Save messages: simulator for edge cases, WhatsApp for the videos.

## Phase 7 — Ex2 Lab result in → prescription out

### Configuration without code — `config/doctor.yaml` (git-ignored; template `config/doctor.example.yaml`)
```yaml
doctor:
  name: Cabinet medical (demo)
  phone_number_id: "<Meta phone number ID of the doctor's WhatsApp>"   # the doctor's number
patients:
  - patient_id: P01
    whatsapp: "+212 6XX XXX XXX"        # normalised to digits
    prescription: data/ordonnances/ordonnance-P01.pdf
    authorized: true                    # doctor's approval
```
- [x] **Live reload** (`registry.py`): the file is re-read when it changes — number, patients, PDFs and authorisations
  apply on the next message, **no restart**. An invalid edit is **rejected** and the last valid config stays in use.

### Flow (`app/ex2_medical/handler.py`) — every check must pass before anything is sent
1. [x] **Identify the sender:** `from` → patient in `doctor.yaml`. Unknown → neutral reply, nothing sent.
2. [x] Text / voice → "send your lab result as a PDF". Non-PDF → refused.
3. [x] Download the PDF, read it (`pypdf`), extract `Identifiant patient … / P0X`. Unreadable → ask to resend.
4. [x] **Cross-check:** the ID in the PDF must be the sender's own ID. Mismatch or no ID → **nothing sent**, warning logged.
5. [x] `authorized: true` required → otherwise "pas encore validée par le médecin".
6. [x] **Delivery ledger** (`prescription_deliveries`, unique **patient + SHA-256 of the prescription**):
   claim → send → mark sent. Already sent → "déjà envoyée le …". **New prescription file = new version → sent again.**
   Send failure → claim released → next lab result retries.
7. [x] Send the PDF as a **document in the same conversation**, to the patient's registered number, with a caption.
- [x] **Router** reads the doctor's number live: PIOLET number → Ex1, doctor's number → Ex2.

### Tests (19 new, 111 total) — `tests/test_ex2.py`
- [x] P01 → ordonnance-P01 · P02 → ordonnance-P02 · ledger row `sent` with the triggering message id
- [x] same result twice → **one** prescription · same webhook twice → one · **6 simultaneous results → one** (5/5 runs)
- [x] P01 sends P02's result → nothing (and P02 never contacted) · unknown number → nothing · PDF without patient ID → nothing
- [x] text → asks for PDF · non-PDF · corrupted PDF · Ex1 number not handled by Ex2
- [x] send failure → released → retried OK
- [x] doctor.yaml: authorise **without restart** · new prescription version re-sent · **doctor number changed live** · invalid edit ignored

### Simulator run (console provider)
```
P01 > Bonjour docteur            bot > …envoyez ici votre résultat d'analyse au format PDF.
P01 > /pdf samples/bilan-P01.pdf bot > [PDF ordonnance-P01.pdf] Bonjour…, voici l'ordonnance préparée pour vous
P01 > /pdf samples/bilan-P01.pdf bot > Votre ordonnance vous a déjà été envoyée le 21/12/2026 à 18:04 (UTC)…
P01 > /pdf samples/bilan-P02.pdf bot > Ce document ne correspond pas à votre dossier patient. Aucune ordonnance…
??? > /pdf samples/bilan-P01.pdf bot > Bonjour, ce numéro n'est pas enregistré auprès du cabinet…
```
- [ ] Real WhatsApp: put your own number as P01 in `config/doctor.yaml` + a doctor number (2nd Meta test number) — after Meta unlock.

✅ **Milestone:** real WhatsApp test with `bilan-P01.pdf` → `ordonnance-P01.pdf` received once. Short demo video.

---

## Phase 8 — Containerize & deploy on Cloud Run

- [x] **`Dockerfile`**: python:3.12-slim + uv (`uv sync --frozen --no-dev`), **Whisper model baked in** at build
  (`ARG WHISPER_MODEL=small`; empty = skip for fast CI builds), non-root user, `HEALTHCHECK` on `/health`, listens on `$PORT`.
- [x] **`.dockerignore`**: no `.env`, `.venv`, tests, samples, `config/doctor.yaml` in the image.
- [x] `docker build --build-arg WHISPER_MODEL= -t predylics-whatsapp-agents .` → built in 98 s on the Mac;
  `docker run … console mode` → `curl /health` → `{"status":"ok","version":"0.1.0"}` ✅
- [ ] *(proposed — needs a GCP project with billing)* Artifact Registry push + `gcloud run deploy` (done by the CI `deploy` job),
  then Meta Callback URL → `https://<service>.run.app/webhook`.
- Notes for Cloud Run: **CPU always allocated** (`cpu_idle = false`) because messages are processed after the fast 200;
  `min = max = 1` instance with the SQLite demo DB; Cloud SQL described for production.

---

## Phase 9 — Terraform `infra/main.tf`

Required by the test: **project, region, image as variables**; at least **one app service + its runtime identity + the link**;
other resources may be comments.

- [x] Variables: `project_id`, `region` (europe-west1), `image`, `service_name`, `ex1_phone_number_id`, `llm_model`.
- [x] **Resources (9):** `google_project_service` (APIs) · `google_service_account.runtime` ·
  `google_secret_manager_secret` ×4 (WhatsApp token, App Secret, verify token, Anthropic key — values added with
  `gcloud`, never in state) + `secretAccessor` for the runtime SA · `google_storage_bucket.doctor_files` (doctor.yaml +
  prescriptions, versioned, private) + `objectViewer` · `google_artifact_registry_repository` ·
  **`google_cloud_run_v2_service.app` with `template.service_account = google_service_account.runtime.email`** (the link),
  secrets as env, bucket **mounted read-only at /mnt/doctor**, probes on `/health` · public `run.invoker` (Meta must
  reach the webhook; security = HMAC in the app).
- [x] Outputs: `service_url`, `webhook_url`, `doctor_files_bucket`.
- [x] `lifecycle.ignore_changes` on the image: CI deploys images, Terraform owns the rest.
- [x] **Described in comments** (role + dependencies): Cloud SQL PostgreSQL, Workload Identity Federation + deployer SA
  for GitHub Actions, alerting on "delivery FAILED" / "ex2: MISMATCH" logs.
- [x] HCL parsed OK (python-hcl2).
- [x] On the Mac: `terraform -chdir=infra fmt` (no change) · `init -backend=false` · `validate` → **Success! The configuration is valid.**
  (Terraform v1.17.3, hashicorp/google v8.12.0; `infra/.terraform.lock.hcl` committed to pin the provider)
- [ ] Same checks in CI.
- [ ] *(proposed)* `terraform apply -var project_id=… -var image=…`.

---

## Phase 10 — CI/CD `.github/workflows/ci.yml` (GitHub Actions — real file, runs on the real repo)

```
lint ──▶ test ──┐
                ├──▶ docker (build + smoke test) ──▶ deploy (main only, approval, Cloud Run)
terraform ──────┘
```
- [x] **Triggers:** `pull_request` (all branches), `push` to `main`, manual `workflow_dispatch`; older runs of the same
  branch are cancelled (`concurrency`).
- [x] **lint:** `uv sync --frozen` → `ruff check` → `ruff format --check`
- [x] **test** (needs lint): `uv run pytest` (live tests excluded)
- [x] **terraform** (parallel): `fmt -check` → `init -backend=false` → `validate`
- [x] **docker** (needs test + terraform): build without the model, run the container in console mode, `curl /health`
- [x] **deploy** (needs docker): only on `main`, GitHub environment `production` (manual approval), only if the
  `GCP_PROJECT_ID` variable exists; auth by **Workload Identity Federation** (`id-token: write`, no JSON key);
  build with model → push to Artifact Registry → `gcloud run deploy` → smoke test the URL.
- [x] **Stop conditions:** any failing step fails its job and every job that `needs` it; deploy never runs on PRs or forks.
- [x] **First run green on GitHub** (CI/CD #1, commit 33f2948, 2 min 34 s): lint ✅ terraform ✅ test ✅ docker ✅ · deploy skipped (no GCP vars — expected).
- [x] Node.js 20 deprecation warnings fixed: `checkout@v6`, `setup-uv@v7`, `setup-terraform@v4`, `google-github-actions/*@v3` (all Node 24).

## Phase 11 — README

- [x] Written in **French** (language of the test and of the bots), 290 lines.
- [x] **📍 Deliverables map** (table: every requested item → file/folder) — required by the test.
- [x] Demo section (simulator transcript with real Claude answers) — [ ] add the WhatsApp video links.
- [x] Architecture: Mermaid diagram + 5 design principles (AI understands / code computes, no AI validation,
  idempotency, swappable provider, config without code).
- [x] Ex1 table "test requirement → implementation"; Ex2 table of the 5 checks + `doctor.yaml` example.
- [x] Quick start, simulator, real WhatsApp (ngrok + Meta webhook), environment variables.
- [x] Tests table (file → what it covers); Terraform table (resource → role); CI/CD jobs, triggers, stop conditions.
- [x] **✅ Tested commands vs 📝 proposed steps** — two separate tables, with the observed results — required by the test.
- [x] Known limits (Meta lock 131031, SQLite, patient identity) + security section.

## Phase 12 — Final review & submission

- [x] No secrets in the repo: all 6 `.env` secrets + key patterns searched in the 17 commits → none; `.env`, `doctor.yaml`, DB not tracked.
- [ ] **Rotate secrets after the test:** Meta App Secret (Reset), Anthropic key (revoke `test.`), Meta tokens, **Infobip API keys `predylics-demo` + the 2nd key** (pasted in chat), Infobip webhook token.
- [x] Fresh clone from GitHub → `uv sync --frozen` → ruff OK → **153 tests pass**.
- [x] Both WhatsApp demos recorded (hybrid mode) and checked frame by frame.
- [x] Repo public; demo videos public on Google Drive (checked signed out).
- [ ] Reply **to the original email** (contact@predylics.com) with: GitHub link, demo videos,
  how to test, and availability for the CTO interview.

✅ **Milestone:** email sent. 🎯

---

## Session log

| Date | What happened |
|---|---|
| 2026-12-21 | Test received & analysed. Plan written. Stack chosen (Python/FastAPI, Claude, faster-whisper, Meta Cloud API). |
| 2026-12-21 | Meta app **PIOLET Orders** + portfolio **Houcine Dev** created; test number +1 555 653 5350; inbound webhook OK. |
| 2026-12-21 | Outbound blocked: **131031 Business Account locked** (new account). Provider abstraction + Twilio Plan B decided. |
| 2026-12-21 | Anthropic key created; Python 3.12.16 via uv; GitHub repo created. **Phase 0 done.** |
| 2026-12-21 | **Phase 1 done:** skeleton, validated config, `/health`, 9 tests green, `.env` filled, first commit. |
| 2026-12-21 | **Phase 2 built:** provider layer (Meta + console), signed webhook, dedupe, router, simulator; 32 tests green. |
| 2026-12-21 | **Phase 3 built:** stock, versioned quotes, idempotent atomic confirmation, French messages, intents; 72 tests green. |
| 2026-12-21 | **Phase 4 built:** Claude agent with tools, guardrails (code-only validation), memory, fallbacks; 86 tests green. |
| 2026-12-21 | **Phase 4 validated live:** real Claude Haiku runs the spec scenario and asks on ambiguity (2/2 live tests). |
| 2026-12-21 | **Phase 5 built:** local faster-whisper (fr) for voice notes, transcript echo, PyAV pin; 92 tests green. |
| 2026-12-21 | **Phase 7 built:** Ex2 relay with 5 safety checks, delivery ledger, live doctor.yaml reload; 111 tests green. |
| 2026-12-21 | **Phases 9–10 written:** Dockerfile, Terraform (Cloud Run + runtime SA + secrets + bucket + registry), GitHub Actions pipeline. |
| 2026-12-21 | **Phase 11:** full French README (deliverables map, architecture, tested vs proposed). |
| 2026-12-21 | **Twilio provider** built as a backup (HMAC-SHA1 webhooks, signed PDF links; 124 tests green). Decision: keep **Meta** as main provider, retest tomorrow. |
| 2026-12-21 | Twilio: no trial in Morocco. **Infobip** free trial works (test sender +44 7860 088970, message received). `InfobipProvider` built; 134 tests green. |
| 2026-12-21 | Infobip: outbound + our whole chain proven on the real phone; **inbound never reaches the account** on the shared trial number (empty inbound log). Decision: hybrid (free). |
| 2026-12-21 | Decision: **no paid provider**. Built `WHATSAPP_PROVIDER=hybrid` (simulator in, real WhatsApp out via Infobip); 138 tests green. Next: record Ex1 + Ex2 videos in hybrid mode. |
| 2026-12-21 | Demo bug: "Merci, bonne journée" after confirmation -> model created Devis 3. Fix: deterministic courtesy reply (`is_courtesy`) + prompt rule 9; regression test. 148 tests green. |
| 2026-12-21 | Ex2 demo: real prescription PDF delivered on the phone via Infobip. Texts made context-aware (name, thanks before/after delivery, no medical answers -> contact the practice); courtesy detection handles "Mercii", "Merci bcp". 152 tests green. |
| 2026-12-21 | Both demo videos recorded, edited (crop) and uploaded to Google Drive; README demo section filled. |
