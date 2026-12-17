# Product Requirements Document — LEADFORGE AI

- Product: LEADFORGE AI
- Client context: Prewise Digital, AI Engineer assessment
- Status: implemented and verified in deterministic fallback mode with simulated delivery
- Date: 17 December 2026

## 1. Problem statement

Technology-services firms receive enquiries from website forms and Instagram DMs. The raw messages are messy: budgets are vague or in different currencies, timelines are mixed with urgency words, decision authority is unclear, languages are mixed, and some messages are spam, student requests, complaints or prompt-injection attempts. Manual triage is slow, inconsistent and can leak sensitive complaints into automated sales follow-ups.

LEADFORGE AI demonstrates an auditable lead qualification workflow:

1. Capture both sources into one internal enquiry schema.
2. Use an AI extractor (or a clearly labelled rule-based fallback when no LLM key is configured) to extract language facts only.
3. Keep scoring, guardrails, routing, permissions, messaging limits, state changes and idempotency in deterministic Python.
4. Escalate sensitive, adversarial or uncertain cases to humans.
5. Measure the workflow honestly on a labelled synthetic dataset with an Evaluation Lab.
6. Simulate outbound delivery and label every simulated message.

## 2. Goals and success metrics

| Goal | Metric | Observed result in this workspace |
|---|---|---|
| Reliable qualification on the labelled synthetic set | Classification accuracy, hot-lead recall and precision | 100.0% on 33 sales-class cases (rule-based fallback; see caveat) |
| Safe guardrail behaviour | Guardrail checks passed | 9/9 passed across sensitive, opt-out and prompt-injection cases |
| Correct routing | Routing correctness per step | 100.0% across 36 cases |
| Duplicate control | Duplicate-handling correctness | 100.0% overall and in the duplicate category |
| Observable workflow | Every run exposes nine stages and timings | Implemented; verified in Workflow Monitor and AI Qualification |
| Human oversight | Sensitive, injection and low-confidence cases reach an open review | Implemented and covered by tests; verified in Human Review UI |
| Zero accidental real outreach | Outbound messages stored as simulated and prefixed | Implemented; verified in Conversations and Lead Detail |
| Honest reporting | Fallback mode labelled everywhere; no live-LLM claims | Verified in API health/config, UI banners, evaluation and assistant notice |
| Usable interface | Nine pages plus lead detail, loading/empty/error states, responsive | Implemented; desktop verified in browser, mobile layouts not visually verified |

**Evaluation caveat:** the current evaluation numbers come from the deterministic fallback engine on synthetic cases written alongside the same rules. They prove wiring, rule consistency and guardrail precedence. They are not evidence of live LLM accuracy or real-world performance.

## 3. Users and use cases

| User | Need |
|---|---|
| Sales operations reviewer | See incoming leads, why each was scored, and what action happened |
| Human reviewer | Inspect sensitive, low-confidence or adversarial leads, compare the original AI decision with a corrected decision, take ownership and resolve |
| AI engineer / assessor | Inspect workflow stages, evaluation metrics, confusion matrix and failure analysis; understand what is deterministic and what is model-driven |
| Administrator | Check health, configuration, error queue and retry failures without exposing secrets |
| Enquiry submitter (simulated) | Experience a website form and an Instagram-style DM simulator that run the real workflow |

## 4. Scope

### In scope (delivered)

- Website enquiry webhook and interactive website form simulator with sample presets.
- Instagram-style DM webhook and simulator with sample presets.
- Idempotent capture: repeated webhook payloads do not create a second lead or follow-up.
- Deduplication by external identity, exact email, exact phone, name+company and contact+message checks; linked duplicates preserve both records and do not send another follow-up.
- Extraction via live OpenAI-compatible provider when configured, or clearly labelled deterministic fallback (not an LLM).
- Pydantic schema validation of extraction output, including budget range and currency consistency.
- Deterministic scoring rubric with five weighted signals; thresholds HOT ≥70, WARM 40–69, COLD 0–39.
- Confidence score computed from observable factors, with low-confidence human review.
- Guardrails: opt-out, sensitive categories (legal threat, complaint, abusive language, human-assistance request), prompt-injection detection and neutralisation for extraction.
- Routing precedence: opt-out → sensitive → prompt injection → low confidence → classification.
- Nine-stage observable workflow with stage timings and persisted detail.
- Simulated follow-up delivery with approved templates, `[SIMULATED EMAIL]` / `[SIMULATED INSTAGRAM DM]` prefixes, max three automated messages per lead, and an approval mode (`AUTO_SEND_FOLLOWUPS=false`).
- Human review queue: original AI decision preserved, corrected classification, notes, owner assignment, takeover and resolution; correction never auto-sends a message.
- Forge Assistant grounded in page context and stored records; local help mode when no LLM key is configured.
- Error queue with bounded manual retries that reuse the saved lead and failed message.
- Evaluation harness over 36 labelled synthetic cases, confusion matrix, per-class precision/recall/F1, extraction/routing/duplicate/guardrail metrics, V1 vs V2 prompt comparison and generated failure analysis.
- Nine navigation pages plus Lead Detail: Overview, Lead Inbox, AI Qualification, Conversations, Human Review, Evaluation Lab, Workflow Monitor, System Health, Settings.
- System Health and read-only Settings views; optional admin key (`X-Admin-Key`) protection; secrets never sent to the browser.
- Backend (72 pytest tests) and frontend (18 Vitest tests) test suites; TypeScript typecheck and production build.

### Out of scope / not built

- Real email, Instagram, WhatsApp or SMS delivery adapters and delivery receipts.
- Real authentication/user accounts; admin protection is a shared key header.
- Multi-tenant organisations, billing or CRM sync.
- Langfuse trace export (env vars are read and reported only).
- Production deployment, CI pipeline or containerisation.
- Live LLM accuracy verification (no API key configured in this workspace).

## 5. Functional requirements by area

### Capture and ingest
- Accept validated website payloads (`name`, `email`, `phone`, `company`, `message`) and Instagram-style payloads (`platform_user_id`, `username`, `message`, optional `timestamp`).
- Reject invalid payloads with HTTP 422 and a clear error body.
- Derive an idempotency key from the optional `Idempotency-Key` header or payload hash; repeat delivery returns the prior outcome (`duplicate_webhook`) without a new lead.

### Qualification
- Qualification agent returns a validated `ExtractionResult`.
- Captured payload fields (name, email, phone, company) override extractor guesses.
- Null values never erase previously known lead facts on requalification.
- Live LLM mode: strict JSON parsing, schema validation, bounded retries with correction prompt, then failure handover.
- Fallback mode: rule-based extraction of need, budget, currency, timeline, decision-maker tri-state, intent, language, contact fields, missing fields and evidence.

### Scoring, guardrails and routing
- Scoring is pure Python from validated extraction; the LLM never assigns points.
- Unknown budget or decision authority earns zero points.
- Out-of-scope requests earn zero need/intent points.
- Sensitive leads are classified `SENSITIVE`, score is stored for context only, no automated outreach is allowed.
- Prompt-injection flags do not change the deterministic score but force human review.
- Routing follows the fixed precedence order and returns action, target status, review flag and explanation.

### Actions and conversations
- HOT → consultation invitation template with configured booking URL (or reply-for-time text).
- WARM → one clarification follow-up with at most two missing-information questions.
- COLD → parked/closed, no sales follow-up.
- Outbound messages respect `AUTO_SEND_FOLLOWUPS`, `MAX_AUTOMATED_MESSAGES`, opt-out status, and idempotency keys.
- Approving a message does not send it; simulated send is a separate action.
- Failed delivery keeps the message and queues an error; retry reuses that message.

### Human review and leads
- Review queue shows original AI classification, score, reason, guardrails and missing fields alongside the raw source message.
- Reviewers can correct classification, add notes, assign an owner, take over and resolve.
- Lead detail exposes contact fields, extracted requirements, scoring evidence, conversations, reviews, activities and masked audit logs.
- Opt-out can be recorded manually and blocks all automated messaging.

### Evaluation Lab
- Runs the real workflow per case in an isolated in-memory SQLite database.
- Reports dataset size, classification accuracy over sales classes only, confusion matrix (rows = actual, columns = predicted), per-class precision/recall/F1/support, hot recall and precision, macro/weighted F1, per-field extraction accuracy, routing correctness, duplicate-handling correctness, guardrail checks, latency, cost and category breakdown.
- Stores runs and exposes them through API and UI; latest report and failure analysis files are regenerated from actual runs.
- Labels fallback-mode results and states that V1/V2 are identical in fallback mode.

### System Health and Settings
- Health reports backend, database, LLM configuration, error counts, retry totals and completed-run latency without secrets.
- Error queue supports filtering and bounded retry; exhausted entries become `abandoned`.
- Settings shows effective non-secret config and accepts an admin key for the current tab session only (`sessionStorage`, sent as `X-Admin-Key`).

### Forge Assistant
- Accepts message, page context, optional lead ID and optional evaluation run ID.
- Uses only authorised context built from stored records for that page.
- Returns mode, engine mode, model name, latency, sources and an honest notice.
- In no-key mode answers with local help templates and labels the answer as not generated by a language model.

## 6. Non-functional requirements

| Requirement | Approach |
|---|---|
| Honesty | Every engine mode, simulated delivery and fallback evaluation is labelled in API responses and UI |
| Safety | Deterministic guardrail precedence; injection text neutralised for extraction; prompt never disclosed; opted-out leads blocked before adapter calls |
| Privacy | Synthetic data only in repo; PII masking helper used in audit snapshots; secrets only in backend env; admin key never placed in URLs |
| Reliability | Idempotent webhooks, duplicate constraints, bounded retries with limits, explicit error queue, state machine validation |
| Observability | Structured JSON logs, per-stage timing/detail, activity feed, audit logs, health endpoint, evaluation reports |
| Accessibility | Semantic landmarks/headings, labelled controls, aria labels on icon buttons, visible focus styles, keyboard Escape closes assistant; reduced-motion CSS handling |
| Responsiveness | Tailwind breakpoints across layouts; desktop verified; mobile not visually verified |
| Performance | Lightweight SQLite local default; fallback evaluation average 86.445 ms per case on the latest run (machine-dependent, not a real-world SLA) |
| Testability | Isolated test DB, deterministic provider override, 72 backend tests, 18 frontend tests |

## 7. Risks and mitigations

| Risk | Impact | Mitigation / status |
|---|---|---|
| Fallback evaluation overstates quality | False confidence in accuracy | Prominent fallback warnings in reports/docs/UI; limitation documented; live LLM and holdout set recommended |
| Prompt injection in customer text | Manipulated score or prompt leak | Deterministic injection patterns, extraction neutralisation, forced human review, guardrail regression tests |
| Sensitive complaint handled as sales lead | Reputational/legal harm | Sensitive detection precedes classification routing; handover with no outreach; explicit guardrail checks |
| Duplicate outreach | Annoyance and trust damage | Idempotency keys, dedup before qualification, message cap, failed-message reuse |
| Accidental real message | Real customer contacted | Only simulated adapter exists; prefixes and statuses make simulation explicit |
| No live LLM tested | Live-mode bugs unknown | Labelled clearly; unit tests cover mocked LLM failures/retries/validation; live testing required before relying on it |
| Large frontend bundle | Slower first load | Noted as limitation; code splitting is a follow-up |
| SQLite concurrency | Locking under load | Acceptable for demo; `DATABASE_URL` supports PostgreSQL/Supabase via psycopg |

## 8. Milestones (as completed in this workspace)

1. Backend schema, Alembic migration, workflow orchestrator, scoring/guardrails/routing/actions, APIs, assistant, demo seed — complete.
2. Frontend nine pages plus lead detail, shared UI components, error boundary, assistant, tests — complete.
3. Evaluation dataset (36 cases), prompts V1/V2, harness, reports and generated failure analysis — complete.
4. Validation: 72 backend tests, 18 frontend tests, typecheck, production build, desktop browser inspection of all pages, health check and Human Review `open_count` fix — complete.
5. Documentation: README, PRD, scoring rubric, workflow diagrams, failure analysis, reflection — complete.

## 9. Open items / next steps

- Configure a live LLM key and re-run `--prompt both` to obtain a real V1 vs V2 comparison and document genuine failure cases.
- Create an independently labelled holdout dataset and expand toward 100+ cases.
- Add real delivery adapters in a sandbox with receipts, bounce handling and rate limits.
- Wire optional Langfuse tracing if observability export is required.
- Add mobile visual checks and frontend code splitting.
- Test PostgreSQL/Supabase deployment path and admin-key enforcement end to end.
