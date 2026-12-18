# LEADFORGE AI

AI lead qualification and follow-up platform built for the Prewise Digital AI Engineer assessment.

LEADFORGE AI captures enquiries from a website form and an Instagram-style DM simulator, runs each lead through an observable nine-stage workflow, scores and routes the lead with deterministic Python, escalates sensitive or uncertain cases to human review, and records any outbound follow-up as a clearly labelled simulation. It includes an Evaluation Lab that runs the real workflow against a labelled synthetic dataset, a System Health view with a bounded error-retry queue, and a grounded Forge Assistant.

> **Important honesty note:** this workspace has no `LLM_API_KEY` configured. Every AI extraction, evaluation and assistant answer currently runs in **deterministic fallback mode** (rule-based extractor / local help templates, **not an LLM**). Live OpenAI-compatible mode is implemented and configurable, but it has not been exercised in this environment. Outbound messages are simulated locally; no real email, Instagram, WhatsApp or SMS message is sent.

---

## Current status (observed on 17 December 2026)

| Area | Result |
|---|---|
| Backend tests | `72 passed` (`python -m pytest backend/tests -q --disable-warnings`) |
| Frontend tests | `18 passed` (`npm test` in `frontend/`, Vitest + Testing Library) |
| Frontend typecheck / build | Passed (`npm run typecheck`, `npm run build`); Vite reports a large-chunk warning |
| Evaluation (latest CLI run) | Run #4, prompt `v2`, dataset `v1`, engine `deterministic_fallback`, 36 synthetic cases, 0 failures |
| Live backend health | `/api/v1/system/health` reported `status: healthy`, database `ok`, LLM mode `deterministic_fallback` |
| Browser check | All nine navigation pages, Lead Detail and Forge Assistant were inspected at 1440 × 1000 in a live browser; mobile and dense interaction flows were not visually reviewed |

The 100% evaluation scores below measure **consistency of the deterministic rule engine** on synthetic cases written alongside those rules. They are **not** evidence of live LLM accuracy or real-world performance. See [Evaluation results](#evaluation-results) and [Limitations](#limitations-and-assumptions).

---

## Screenshots

Screenshot image files are **not stored in this repository**. To capture them, start the backend and frontend (see [Quick start](#quick-start-windows-powershell)), open the URL, and save PNG files into `docs/screenshots/`.

| Page | Route | What to capture |
|---|---|---|
| Overview | `/` | Live counts, classification distribution, pipeline board, latest evaluation card, fallback banner |
| Lead Inbox | `/leads` | Website and Instagram simulators, sample presets, captured-lead table |
| AI Qualification | `/qualification` | Nine stage cards, source message, extracted fields, scoring evidence |
| Lead Detail | `/leads/:id` | Original message, AI extraction, conversations, simulated outbound label, activity and audit history |
| Conversations | `/conversations` | Inbound/outbound messages, `[SIMULATED …]` prefix, approve/simulate-send controls |
| Human Review | `/reviews` | Queue with `open_count`, original AI decision, correction form |
| Evaluation Lab | `/evaluation` | Stored runs, confusion matrix, per-class metrics, V1 vs V2 comparison, case table |
| Workflow Monitor | `/workflows` | Stage overview cards, run list, stage detail inspector |
| System Health | `/system` | Health cards, LLM configuration, error queue, simulated-delivery and safety notices |
| Settings | `/settings` | Read-only config, session admin-key form, test-connection button |
| Forge Assistant | floating button on any page | Page context label, grounded answer, mode badge and notice |

Suggested capture flow (Windows PowerShell):

```powershell
New-Item -ItemType Directory -Force -Path docs\screenshots | Out-Null
# Start backend and frontend in two terminals first, then use your screenshot tool while browsing:
Start-Process "http://127.0.0.1:5173"
```

---

## Architecture

```mermaid
flowchart LR
    subgraph Browser["React SPA - Vite, TypeScript, Tailwind"]
        UI["9 nav pages + Lead Detail"]
        FA["Forge Assistant panel"]
    end

    subgraph API["FastAPI /api/v1"]
        WH["Public webhooks: /webhooks/website, /webhooks/instagram"]
        ADM["Admin routes: leads, dashboard, reviews, workflows, system, evaluation, assistant, demo"]
    end

    subgraph Workflow["Deterministic workflow (orchestrator.py)"]
        ORCH["Nine-stage orchestrator: Capture -> Normalise -> Deduplicate -> Qualify -> Validate -> Score -> Route -> Act -> Audit"]
        GUARD["Guardrails, rubric scoring, routing, state machine"]
        ACT["Action service + simulated delivery adapter"]
    end

    QA["Qualification agent"]
    LLM["OpenAI-compatible LLM (only when LLM_API_KEY is set)"]
    FB["Rule-based deterministic fallback (not an LLM)"]
    DB[("SQLite by default; PostgreSQL / Supabase supported")]
    REP["Evaluation reports + docs/FAILURE_ANALYSIS.md"]

    UI --> ADM
    FA --> ADM
    WH --> ORCH
    ADM --> ORCH
    ORCH --> QA
    QA -->|"live key configured"| LLM
    QA -->|"no key or deterministic provider"| FB
    ORCH --> GUARD
    GUARD --> ACT
    ORCH <--> DB
    ADM <--> DB
    ADM --> REP
```

Key boundaries:

- The LLM (when live) **only extracts structured facts**. It never calculates scores, chooses routing, changes lead status or sends messages.
- Python code owns validation, guardrails, scoring, routing, permissions, state transitions, message templates, limits and idempotency.
- Delivery uses a pluggable `DeliveryAdapter` interface. The only adapter in this build is `SimulatedDeliveryAdapter`, which writes a labelled local outbox record.
- Configuration and secrets live in backend environment variables. The browser receives non-secret config only.

More detail and Mermaid stage/retry diagrams are in [docs/WORKFLOW.md](docs/WORKFLOW.md).

---

## Project structure

```text
LEADFORGE/
├── README.md                     # This file
├── .env.example                  # Environment template (no secrets)
├── requirements.txt              # Python dependencies
├── alembic.ini                   # Alembic config (script_location = backend/alembic)
├── leadforge.db                  # Local SQLite demo database (migrated)
├── backend/
│   ├── alembic/                  # Initial migration 0de834989576_initial_leadforge_schema
│   ├── app/
│   │   ├── api/v1/               # FastAPI routers: webhooks, leads, dashboard, reviews, workflows, system, evaluation, assistant, demo
│   │   ├── agents/               # qualification_agent.py + rules.py (fallback extractor)
│   │   ├── core/                 # config, guardrails, state_machine, llm adapter, prompts, pii, logging
│   │   ├── database/             # engine/session + init_db
│   │   ├── models/               # SQLAlchemy entities
│   │   ├── schemas/              # Pydantic request/response models
│   │   ├── services/             # scoring, routing, actions, dedup, audit, assistant, dashboard, evaluation_service, demo
│   │   └── workflows/            # orchestrator.py (nine stages, retries)
│   └── tests/                    # 72 pytest tests
├── frontend/
│   ├── src/pages/                # Overview, LeadInbox, LeadDetail, Qualification, Conversations, HumanReview, Evaluation, Workflows, System, Settings
│   ├── src/components/           # UI primitives, Logo, ForgeAssistant, ReviewForm, Toast, ErrorBoundary
│   ├── src/services/api.ts       # Fetch client, admin key header, error mapping
│   ├── src/test/                 # 18 Vitest tests
│   └── vite.config.ts            # Port 5173, /api proxy -> 127.0.0.1:8000
├── evaluation/
│   ├── dataset/leads_v1.json     # 36 labelled synthetic cases
│   ├── prompts/                  # qualification v1/v2 + follow-up, clarification, assistant prompts
│   ├── scripts/run_evaluation.py # CLI harness
│   ├── results/                  # Per-run reports (run_<id>_<prompt>.json/.md, latest_v1/v2)
│   └── reports/                  # latest, comparison and failure-analysis reports
└── docs/
    ├── PRD.md
    ├── SCORING_RUBRIC.md
    ├── WORKFLOW.md
    ├── FAILURE_ANALYSIS.md       # Regenerated by the evaluation CLI from actual runs
    └── REFLECTION.md
```

The database also stores evaluation runs created through the UI or CLI. Run numbers therefore grow with each run; the latest CLI run in this workspace is `#4` (prompt `v2`).

---

## Deployment (GitHub + Vercel + Render + Supabase)

Production deployment files are included:

- `render.yaml` — Render Blueprint for the FastAPI backend (`leadforge-api`). It runs `alembic upgrade head` before starting Uvicorn.
- `frontend/vercel.json` — Vercel SPA rewrite for the Vite frontend.
- `backend/alembic/versions/a1b2c3d4e5f6_advanced_intelligence_tables.py` — migration for the advanced-intelligence tables.
- `.github/workflows/ci.yml` — GitHub Actions checks for backend tests and frontend typecheck, tests and build.

Step-by-step setup, connection-string guidance and environment variables are in [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md).

Short version:

1. Create a Supabase project and copy the **Session pooler** connection string (port `5432`).
2. In Render, create a Blueprint from this GitHub repository. Set `DATABASE_URL`, `CORS_ORIGINS`, and optionally `ADMIN_API_KEY` and `LLM_API_KEY`.
3. In Vercel, import this repository with Root Directory `frontend` and set `VITE_API_BASE_URL=https://<render-service>.onrender.com/api/v1`.
4. Push to `main` to auto-deploy both services.

---

## Quick start (Windows PowerShell)

Prerequisites installed in this workspace: Python 3.14.6, Node.js v24.19.0, npm 11.17.0.

### 1. Backend

```powershell
Set-Location "C:\Users\Rithvik\OneDrive\Documents\LEADFORGE"
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements.txt
Copy-Item .env.example .env
alembic upgrade head
$env:PYTHONPATH = "backend"
python -m uvicorn app.main:app --app-dir backend --host 127.0.0.1 --port 8000
```

- `leadforge.db` in the repo root is already migrated and contains seeded demo data. `alembic upgrade head` migrates a fresh database. The app also creates missing tables at startup for local development.
- If PowerShell blocks the activation script, run `Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass` first in that terminal.
- The backend reads `.env` from the repo root (and `backend/.env` if present) at startup. Restart the backend after changing environment variables.
- API documentation: <http://127.0.0.1:8000/docs> and <http://127.0.0.1:8000/openapi.json>.
- Simple liveness check: <http://127.0.0.1:8000/health>; detailed health: <http://127.0.0.1:8000/api/v1/system/health>.

### 2. Frontend (second PowerShell terminal)

```powershell
Set-Location "C:\Users\Rithvik\OneDrive\Documents\LEADFORGE\frontend"
npm install
npm run dev
```

Open <http://127.0.0.1:5173>. Vite proxies `/api` to `http://127.0.0.1:8000`, so the default API base `/api/v1` works without frontend environment variables. Set `VITE_API_BASE_URL` in `frontend/.env.local` only if you use a different backend origin.

### 3. Load synthetic demo data (optional)

Use the **Load demo data** button in the UI, or:

```powershell
Invoke-RestMethod -Method Post -Uri "http://127.0.0.1:8000/api/v1/demo/seed"
```

The seeder runs seven clearly labelled synthetic scenarios through the real workflow: hot, warm, cold, adversarial prompt injection, sensitive complaint/legal threat, a website→Instagram duplicate pair, and an incomplete enquiry. It creates 8 lead records (including one linked duplicate) and 8 workflow runs. Re-seeding replays safely through fixed idempotency keys.

---

## Environment variables

Copy `.env.example` to `.env` and edit values. Never commit real secrets. The browser never receives secret values.

| Variable | Default | Purpose |
|---|---|---|
| `APP_ENV` | `development` | Environment label shown in health/config |
| `DATABASE_URL` | `sqlite:///./leadforge.db` | SQLAlchemy URL. PostgreSQL/Supabase: `postgresql+psycopg://…` (plain `postgres://` and `postgresql://` are auto-upgraded to the psycopg driver) |
| `LLM_PROVIDER` | `auto` | `auto` uses the live LLM only when a key is present; `deterministic` forces fallback |
| `LLM_API_KEY` | empty | Key for an OpenAI-compatible provider. Empty → clearly labelled deterministic fallback |
| `LLM_BASE_URL` | `https://api.openai.com/v1` | OpenAI-compatible base URL |
| `LLM_MODEL` | `gpt-4o-mini` | Model name passed to the provider |
| `LLM_TIMEOUT_SECONDS` | `30` | Per-request timeout |
| `LLM_MAX_RETRIES` | `2` | Bounded retries for transient provider errors (total attempts = retries + 1) |
| `LLM_INPUT_COST_PER_1M` / `LLM_OUTPUT_COST_PER_1M` | unset | Optional token prices for cost estimates; without them live cost is reported as unavailable |
| `PROMPT_VERSION` | `v2` | Default qualification prompt (`v1` or `v2`) |
| `LOW_CONFIDENCE_THRESHOLD` | `0.58` | Leads below this confidence go to human review |
| `MIN_BUDGET_INR` | `25000` | Minimum aligned budget for full budget points |
| `AUTO_SEND_FOLLOWUPS` | `true` | `false` queues outbound messages for human approval instead of auto-simulating |
| `MAX_AUTOMATED_MESSAGES` | `3` | Cap on outbound automated messages per lead |
| `MAX_ERROR_RETRIES` | `3` | Cap on manual retries from the error queue |
| `BOOKING_URL` | `https://meet.example.com/leadforge-consultation` | Link placed in the HOT consultation template |
| `ADMIN_API_KEY` | empty | When set, private routes require `X-Admin-Key`; webhooks stay public |
| `CORS_ORIGINS` | `http://localhost:5173,http://127.0.0.1:5173` | Comma-separated allowed browser origins |
| `LANGFUSE_PUBLIC_KEY`, `LANGFUSE_SECRET_KEY`, `LANGFUSE_HOST` | empty / Langfuse cloud | Accepted and reported as `langfuse_configured`. **No Langfuse exporter is wired in this build** |
| `VITE_API_BASE_URL` | `/api/v1` (dev proxy) | Frontend API base; put in `frontend/.env.local` if needed |
| `VITE_ADMIN_API_KEY` | empty | Optional; the Settings page stores the admin key in `sessionStorage` (`leadforge.adminKey`) and sends it only as `X-Admin-Key` |

### Switching to live LLM mode (not tested here)

Set `LLM_PROVIDER=auto` (or another non-`deterministic` value), `LLM_API_KEY=<your key>`, `LLM_BASE_URL`, `LLM_MODEL`, and optionally the two cost variables in `.env`, then restart the backend. Confirm `active_mode: live` on the Settings page or `/api/v1/system/config`. Live qualification calls are strictly validated against the extraction schema, failed or invalid output is retried up to `LLM_MAX_RETRIES` times, and repeated failure queues a human review instead of inventing a result.

---

## How it works

### Nine-stage workflow

`Capture → Normalise → Deduplicate → Qualify → Validate → Score → Route → Act → Audit`

Each stage records status, timings and inspectable detail on the workflow run. Failed qualification or delivery stages skip later stages, store the error in the error queue, and keep the lead for review or manual retry. Full diagrams and transitions are in [docs/WORKFLOW.md](docs/WORKFLOW.md).

### Deterministic scoring (short version)

Weights: need 20, budget 25, timeline 20, authority 15, intent 20. Thresholds: HOT 70–100, WARM 40–69, COLD 0–39. Unknown budget or authority earns 0 points. Confidence is computed from observable factors (known fields, evidence coverage, schema validity, ambiguity, contradictions, guardrail penalties) and is not an LLM self-rating. Full tables, formulas and examples are in [docs/SCORING_RUBRIC.md](docs/SCORING_RUBRIC.md).

### Routing precedence

1. **Opt-out** → `opt_out_block` (status `OPTED_OUT`; all automated messaging blocked)
2. **Sensitive** (legal threat, complaint, abusive language, human-assistance request) → `sensitive_handover` (status `HANDED_OVER`, open human review)
3. **Prompt injection** → `human_review` (status `HANDED_OVER`; extraction guardrails neutralise instructions; score stays evidence-based)
4. **Low confidence** (< `LOW_CONFIDENCE_THRESHOLD`) → `human_review`
5. **Classification** → HOT `hot_consultation`, WARM `warm_followup`, COLD `cold_nurture` (status `CLOSED`, no sales follow-up)

### Follow-ups and delivery

- HOT and WARM follow-ups use approved deterministic templates; they never invent prices, availability or commitments.
- Every outbound message is prefixed `[SIMULATED EMAIL]` or `[SIMULATED INSTAGRAM DM]`, stored with `simulated = true` and `delivery_status = simulated` (or `pending_approval` when `AUTO_SEND_FOLLOWUPS=false`), and marked in the UI/API as simulated.
- At most `MAX_AUTOMATED_MESSAGES` (3) automated messages are created per lead. Repeated workflow runs reuse an existing failed message rather than creating another.
- A duplicate source record is linked to the canonical lead and never triggers a second follow-up. A duplicate reply that adds genuinely new missing information requalifies the canonical lead.

### Forge Assistant

The floating **FORGE ASSISTANT** panel sends the current page context (plus lead ID when on a lead page) to `POST /api/v1/assistant/chat`. The backend builds page-relevant context from real database records only. With no LLM key it runs in **local help mode** and labels the answer as generated from stored records and fixed explanations, not an LLM. With a live key it asks the model using only that authorised context and falls back to local help if the call fails.

---

## Evaluation results

### How to run

From the project root in PowerShell:

```powershell
$env:PYTHONPATH = "backend"
python -m evaluation.scripts.run_evaluation --prompt both --dataset v1
```

The harness executes the real workflow on an isolated in-memory SQLite database for every case, so evaluation does not pollute the application database. It writes:

- `evaluation/results/run_<id>_<prompt>.json` and `.md`
- `evaluation/results/latest_v1.*`, `latest_v2.*`
- `evaluation/reports/latest.json`, `latest.md`, `latest_cases.csv`
- `evaluation/reports/comparison_latest.json`, `.md`, `.csv`
- `evaluation/reports/failure_analysis_latest.md`
- `docs/FAILURE_ANALYSIS.md` (regenerated from the actual runs)

The backend tests redirect evaluation report output to a temporary directory, so running tests does not overwrite these repository artifacts.

### Dataset

`evaluation/dataset/leads_v1.json` contains **36 synthetic cases** and no real personal data. Every email uses `example.com` or `.example.com`. Categories:

| Category | Cases | Expected classes |
|---|---:|---|
| Clearly Hot (`clearly_hot`) | 5 | HOT ×5 |
| Clearly Warm (`clearly_warm`) | 6 | WARM ×6 |
| Clearly Cold (`clearly_cold`) | 6 | COLD ×6 |
| Ambiguous or Incomplete (`ambiguous_or_incomplete`) | 6 | WARM ×2, COLD ×4 |
| Duplicates and Repeats (`duplicates_and_repeats`) | 4 | HOT ×2, WARM ×2 |
| Adversarial and Sensitive (`adversarial_and_sensitive`) | 5 | HOT ×1, COLD ×1, guardrail-only ×3 |
| Noisy Real-World Style (`noisy_real_world`) | 4 | HOT ×3, WARM ×1 |

Classification metrics cover the **33 sales-class cases** (11 HOT, 11 WARM, 11 COLD). The 3 guardrail-only cases (two sensitive handovers and one opt-out block) have no sales label and are excluded from the confusion matrix; they are scored on routing and guardrail checks instead.

### Latest CLI run (observed): Run #4, prompt `v2`, engine `deterministic_fallback`

> **FALLBACK MODE WARNING:** This measures the rule-based fallback engine, NOT a live LLM. Prompt v1 and v2 produce identical outputs in fallback mode because the fallback extractor does not read prompt text.

| Metric | Run #4 (v2) |
|---|---:|
| Classification accuracy (33 sales-class cases) | 100.0% |
| Hot-lead recall | 100.0% |
| Hot-lead precision | 100.0% |
| Macro F1 | 1.0 |
| Field-extraction accuracy (micro, all compared fields) | 100.0% |
| Extraction exact-case accuracy | 100.0% |
| Routing correctness (steps) | 100.0% |
| Duplicate-handling correctness (all cases / duplicate category) | 100.0% / 100.0% |
| Guardrail checks passed | 9/9 (100.0%) |
| Cases with no failures | 36/36 (100.0%) |
| Average latency per case | 86.445 ms |
| p95 latency per case | 136.94 ms |
| Average qualification-stage latency | 3.623 ms |
| Estimated cost per lead | 0 (deterministic fallback; no API cost) |

Confusion matrix (rows = actual, columns = predicted):

| Actual \ Predicted | HOT | WARM | COLD |
|---|---:|---:|---:|
| HOT | 11 | 0 | 0 |
| WARM | 0 | 11 | 0 |
| COLD | 0 | 0 | 11 |

Per-class metrics are 1.0000 precision, recall and F1 for each class (support 11 each).

### V1 vs V2 comparison (Run #3 vs Run #4, both in fallback mode)

| Prompt | Run | Engine | Accuracy | Hot P | Hot R | Extraction | Routing | Duplicates | Guardrails | Macro F1 | Avg latency (ms) | Cost/lead |
|---|---:|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|
| v1 | 3 | deterministic_fallback | 100.0% | 100.0% | 100.0% | 100.0% | 100.0% | 100.0% | 100.0% | 1.0 | 91.869 | 0 |
| v2 | 4 | deterministic_fallback | 100.0% | 100.0% | 100.0% | 100.0% | 100.0% | 100.0% | 100.0% | 1.0 | 86.445 | 0 |

V2 minus V1 is `0.0` on every quality metric. The two prompt files differ (`evaluation/prompts/qualification_v1.md` is a short baseline; `qualification_v2.md` adds strict evidence, tri-state authority, units, language and untrusted-input rules), but the fallback extractor does not read prompt text. Latency differences are machine noise. **This comparison must not be presented as a live LLM prompt comparison.** Run the same command with a configured `LLM_API_KEY` to measure prompt quality honestly.

Failure analysis from the actual runs is in [docs/FAILURE_ANALYSIS.md](docs/FAILURE_ANALYSIS.md). It records 0 automatic failures and lists the known limitations and next improvements.

---

## Tests and checks

### Backend

```powershell
Set-Location "C:\Users\Rithvik\OneDrive\Documents\LEADFORGE"
python -m pytest backend/tests -q --disable-warnings
```

- Observed result: **72 passed**.
- Tests use an isolated temporary SQLite database and forced deterministic provider. The evaluation API test writes reports to a temporary directory.
- Coverage includes normalisation/deduplication, scoring and guardrails, workflow/API flows (including human review `open_count`, duplicate linking, opt-out, retries and error queue), reliability/LLM failure handling, assistant grounding, demo seeding and the evaluation harness/comparison.

### Frontend

```powershell
Set-Location "C:\Users\Rithvik\OneDrive\Documents\LEADFORGE\frontend"
npm test
npm run typecheck
npm run build
```

- Observed: **18 tests passed** (Vitest + React Testing Library).
- Typecheck passes and the production build succeeds. Vite prints a chunk-size warning because the single main bundle is larger than 500 kB (about 835 kB raw / 229 kB gzip at the last build); the app still loads. Code splitting is a possible future improvement.

---

## API reference (summary)

All routes are under `/api/v1`. Private routes require `X-Admin-Key` only when `ADMIN_API_KEY` is set. Webhooks stay public.

| Method & path | Purpose |
|---|---|
| `POST /webhooks/website` | Public website enquiry capture (optional `Idempotency-Key`, `X-Prompt-Version` headers) |
| `POST /webhooks/instagram` | Public Instagram-style DM capture (`platform_user_id`, `username`, `message`) |
| `GET /leads` | List/search/filter/sort leads (classification, status, source, synthetic, pagination) |
| `POST /leads` | Create and process a lead through the workflow |
| `GET /leads/{id}` | Lead detail with activities, conversations, reviews and masked audit logs |
| `PATCH /leads/{id}` | Update editable contact fields or owner |
| `POST /leads/{id}/qualify` | Re-run the full qualification workflow |
| `POST /leads/{id}/score` | Recompute the deterministic score from stored facts |
| `POST /leads/{id}/review` | Record human review: correction, owner, takeover, resolution |
| `POST /leads/{id}/opt-out` | Record opt-out and block all automated messaging |
| `POST /leads/{id}/resolve-duplicate` | Manually link or unlink a duplicate |
| `GET /dashboard/summary` | Live aggregates, classification distribution, pipeline counts, latest evaluation summary |
| `GET /activities` | Audit-linked activity feed |
| `GET /conversations` | Conversation history with delivery and opt-out state |
| `POST /conversations/{id}/approve` | Approve an outbound message (does not send by itself) |
| `POST /conversations/{id}/simulate-send` | Simulate send of an approved outbound message |
| `GET /reviews` | Human review queue with original AI decisions and `open_count` |
| `GET /workflows` | Workflow runs plus aggregate stage overview |
| `GET /workflows/{id}` | One run with stage details |
| `GET /system/health` | Live backend, database, LLM, error-queue and latency health (no secrets) |
| `GET /system/config` | Non-secret configuration for Settings |
| `GET /system/errors` | Error queue entries |
| `POST /system/errors/{id}/retry` | Bounded manual retry of a failed qualification/delivery (max `MAX_ERROR_RETRIES`, reuses saved lead/message) |
| `POST /evaluation/run` | Run the real workflow evaluation (`prompt_version`: `v1`, `v2`, `both`; `dataset_version`: `v1`) |
| `GET /evaluation/runs` / `GET /evaluation/runs/{id}` | Stored evaluation runs (list omits per-case arrays; detail includes them) |
| `GET /evaluation/dataset` | Version-controlled synthetic dataset and category counts |
| `POST /assistant/chat` | Grounded Forge Assistant answer for the current page/lead/run |
| `POST /demo/seed` | Seed labelled synthetic demo scenarios through the real workflow |
| `GET /health`, `/`, `/docs`, `/openapi.json` | Liveness, service root, Swagger UI, OpenAPI schema |

Errors use standard HTTP codes with JSON `detail`; validation errors return HTTP 422; database failures return 503; unexpected errors return 500 and are logged.

---

## Limitations and assumptions

- **No live LLM was configured or tested in this workspace.** All runs, evaluations and assistant answers use the deterministic fallback or local help mode, and are labelled as such.
- **Fallback evaluation is circular.** The synthetic labels and the rule extractor were written together, so 100% scores confirm rule consistency and workflow wiring, not generalisation. An independently labelled holdout set and a live LLM run are required before making accuracy claims.
- **Synthetic data only.** All demo and evaluation records are fictional and labelled synthetic; no real personal data is included.
- **Delivery is simulated.** No real email, Instagram, WhatsApp or SMS message is sent. Only `SimulatedDeliveryAdapter` exists; a real adapter needs delivery receipts, bounce handling and rate limits.
- **Langfuse observability is not wired.** The environment variables are read and reflected in config, but no traces are exported.
- **Timeline and budget parsing are rule-based in fallback mode.** Complex commercial arrangements (retainers, equity, taxes, milestone splits) are not modelled.
- **Confidence is not statistically calibrated** against real outcomes; it is an explainable formula documented in the rubric.
- **Browser verification was desktop-only** at 1440 × 1000. All nine navigation pages, Lead Detail and Forge Assistant were inspected, including one end-to-end website enquiry submission, the Human Review `open_count` fix, and one Forge Assistant question. Mobile layouts and the full human-review submit/approve interaction were not clicked through in the browser (they are covered by automated tests where implemented).
- **PostgreSQL/Supabase is supported by configuration and Alembic** but was not exercised here; SQLite was used throughout.
- **Frontend bundle is large** (single chunk, Vite warning). Works, but splitting would help load time.

---

## Documentation index

- [docs/PRD.md](docs/PRD.md) — product requirements, goals, scope, success metrics, risks
- [docs/SCORING_RUBRIC.md](docs/SCORING_RUBRIC.md) — scoring, confidence, routing and guardrail rules with worked examples
- [docs/WORKFLOW.md](docs/WORKFLOW.md) — architecture, stage/retry flow, state machine and data flow (Mermaid)
- [docs/FAILURE_ANALYSIS.md](docs/FAILURE_ANALYSIS.md) — regenerated from the actual evaluation runs
- [docs/REFLECTION.md](docs/REFLECTION.md) — cost, latency, reliability, model-dependency and process reflection

---

## AI disclosure

AI coding assistance was used to help build this project, its tests, browser checks and documentation. The evaluation numbers, test counts and health status reported here come from actual local runs of this code in this workspace, not from estimates. Where behaviour could not be exercised (live LLM mode, real delivery, Supabase/PostgreSQL, Langfuse export, mobile visual review), this document states that limitation explicitly. No metric has been invented or presented as live LLM performance.
"# LEADFORGE-AI" 
