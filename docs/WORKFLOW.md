# LEADFORGE AI Workflow

This document describes the system architecture, the nine workflow stages, failure and retry paths, deduplication, and the lead status state machine. Diagrams use Mermaid.

## 1. System architecture

```mermaid
flowchart TB
    subgraph Client["Browser — React 18 + Vite + TypeScript + Tailwind"]
        Pages["Pages: Overview, Lead Inbox, AI Qualification, Conversations, Human Review, Evaluation Lab, Workflow Monitor, System Health, Settings, Lead Detail"]
        Sim["Website form simulator + Instagram DM simulator"]
        Assistant["Forge Assistant panel (page + lead context)"]
    end

    subgraph API["FastAPI /api/v1"]
        Webhooks["Public webhooks: POST /webhooks/website, /webhooks/instagram"]
        Admin["Admin routes (optional X-Admin-Key)"]
        EvalAPI["Evaluation endpoints"]
        AsscAPI["POST /assistant/chat"]
    end

    subgraph Core["Deterministic core"]
        Orchestrator["orchestrator.py — ingest_enquiry(), retry_error()"]
        Normalise["normalisation.py + dedup.py"]
        QualAgent["QualificationAgent"]
        Validate["Pydantic ExtractionResult validation"]
        Score["scoring.py — rubric + confidence"]
        Guard["guardrails.py — sensitive, opt-out, injection"]
        Route["routing.py — precedence table"]
        Act["actions.py — templates, limits, approval, simulated adapter"]
        Audit["audit.py — activities, audit logs, state transitions, errors"]
        SM["state_machine.py — allowed status transitions"]
    end

    Live["OpenAI-compatible LLM — only if LLM_API_KEY set"]
    Fallback["rules.py deterministic fallback — not an LLM"]
    DB[("SQLite default / PostgreSQL Supabase")]
    Reports["evaluation/results + evaluation/reports + docs/FAILURE_ANALYSIS.md"]

    Sim --> Webhooks
    Pages --> Admin
    Assistant --> AsscAPI
    Webhooks --> Orchestrator
    Admin --> Orchestrator
    Admin --> EvalAPI
    AsscAPI --> DB
    Orchestrator --> Normalise
    Orchestrator --> QualAgent
    QualAgent --> Live
    QualAgent --> Fallback
    Orchestrator --> Validate
    Orchestrator --> Guard
    Orchestrator --> Score
    Orchestrator --> Route
    Orchestrator --> Act
    Orchestrator --> Audit
    Audit --> SM
    Orchestrator <--> DB
    Admin <--> DB
    EvalAPI --> Orchestrator
    EvalAPI --> Reports
    Live -. "failures after bounded retries" .-> Audit
    Act -. "delivery failures" .-> Audit
```

**Trust boundary:** incoming customer text is untrusted data. The qualification agent only extracts structured facts. Validation, guardrails, scoring, routing, state transitions, limits and idempotency are deterministic Python. No model output changes a lead status or triggers delivery directly.

## 2. Request lifecycle (happy path)

```mermaid
sequenceDiagram
    autonumber
    participant S as Website form / Instagram simulator
    participant API as FastAPI webhook
    participant O as Orchestrator
    participant DB as Database
    participant QA as Qualification agent
    participant SC as Score + guardrails + route
    participant AC as Action service

    S->>API: POST /api/v1/webhooks/website or /instagram
    API->>O: ingest_enquiry(payload, Idempotency-Key?)
    O->>DB: Check WebhookEvent by idempotency key
    alt Duplicate webhook
        O-->>API: duplicate_webhook (no new lead or follow-up)
    else New enquiry
        O->>DB: Create WebhookEvent, WorkflowRun, Lead (NEW), inbound Conversation
        O->>O: Normalise payload and message
        O->>DB: Deduplicate (external identity, email, phone, name+company, contact+message)
        alt Duplicate lead
            O->>DB: Link new record (DUPLICATE), merge missing fields, keep both sources
            O-->>API: duplicate_linked (later stages skipped)
        else Canonical lead
            O->>QA: qualify(message, seed_fields)
            QA-->>O: ExtractionResult + engine_mode + model + latency
            O->>O: Validate schema, budget range, contact shape
            O->>SC: guardrails + score_lead + decide_route
            SC-->>O: score, class, confidence, review flag, action
            O->>DB: Lead -> SCORED
            O->>AC: execute_action(route)
            AC->>DB: Simulated message / human review / close / block
            O->>DB: Activity + audit logs + Lead status + WorkflowRun completed
            O-->>API: outcome, message, lead summary, workflow with stages
        end
    end
    API-->>S: 201 JSON response (200 on duplicate webhook or failed run)
```

## 3. Nine-stage workflow

Stages are recorded on each `WorkflowRun` with `status` (`pending`, `running`, `completed`, `failed`, `skipped`), timestamps, `duration_ms` and stage-specific `detail`.

```mermaid
flowchart TD
    A["1. Capture<br/>validate payload, idempotency event, create lead NEW + inbound message"]
    B["2. Normalise<br/>NFKC, whitespace, email case, phone digits, message clean, payload hash"]
    C["3. Deduplicate<br/>external identity / exact email / exact phone / name+company / contact+message"]
    C1{"Duplicate match?"}
    D["6. Link duplicate<br/>new lead DUPLICATE, merge missing fields, audit, skip later stages"]
    C2{"Clarification reply adds missing info?"}
    E["4. Qualify<br/>live LLM or deterministic fallback extraction"]
    F["5. Validate<br/>Pydantic schema, budget min/max, contact shape"]
    G["6. Score<br/>guardrails + deterministic rubric + confidence"]
    H["7. Route<br/>opt_out > sensitive > injection > low_confidence > class"]
    I["8. Act<br/>simulate follow-up / create review / park cold / block opt-out / queue approval"]
    J["9. Audit<br/>completed run, output summary, audit log, workflow_completed event"]
    K["Failure handling<br/>mark stage failed, skip remaining, queue ErrorQueue, human review, keep lead"]

    A --> B --> C --> C1
    C1 -- "No" --> E
    C1 -- "Yes" --> C2
    C2 -- "No" --> D
    C2 -- "Yes, requalify canonical" --> E
    E --> F --> G --> H --> I --> J
    E -. "QualificationFailed after retries" .-> K
    F -. "Validation error" .-> K
    I -. "DeliveryError" .-> K
    A -. "Unexpected exception" .-> K
```

### Stage details

| # | Stage | What it does | Persisted detail |
|---:|---|---|---|
| 1 | Capture | Validates source payload, creates idempotent `WebhookEvent`, `WorkflowRun`, Lead in `NEW`, stores the original inbound message. Source payload fields are trusted facts. | source, synthetic flag, demo scenario, idempotency key, lead ID |
| 2 | Normalise | Unicode NFKC, whitespace collapse, email lower-case, phone digits, message cleaning, payload hash. One internal enquiry schema for both sources. | payload hash, idempotency key |
| 3 | Deduplicate | Checks candidates without auto-merging weak matches. Strong match links the new record to a canonical lead; new record is `DUPLICATE`, both preserved, missing fields merged only. A reply adding new missing information requalifies the canonical lead. | duplicate flag, canonical ID, method, score, candidates, merged fields |
| 4 | Qualify | Calls qualification agent. Live mode: OpenAI-compatible call with system/user prompts, strict JSON parse, schema validation, bounded retries with corrective prompt, then failure. Fallback mode: rule extraction. Stored payload fields override guesses. | engine mode, model, prompt version, latency, attempts, cost, extracted fields, fallback reason |
| 5 | Validate | Re-validates `ExtractionResult`, checks budget ordering and contact shape. | valid flag, errors, missing fields |
| 6 | Score | Runs deterministic guardrails, rubric scoring and confidence computation. Updates lead score, class, confidence, reason, missing fields, signal evidence and guardrail flags. Lead moves to `SCORED`. | score, class, confidence, signal breakdown, confidence factors, guardrail flags, missing fields |
| 7 | Route | Applies precedence: opt-out → sensitive → prompt injection → low confidence → HOT/WARM/COLD classification. Writes routing audit and activity. | action, target status, review requirement/reason, explanation |
| 8 | Act | Executes routing through the action service. Simulated adapter records [SIMULATED EMAIL] / [SIMULATED INSTAGRAM DM] messages; human actions create open review; cold closes; opt-out blocks. | action result: sent, simulated, conversation ID, delivery status, review ID, pending approval |
| 9 | Audit | Writes final workflow audit and output summary, marks run completed, event processed. | workflow output, model, prompt version, outcome |

## 4. Lead status state machine

Allowed transitions are enforced in `app/core/state_machine.py`; invalid transitions raise and are not written.

```mermaid
stateDiagram-v2
    [*] --> NEW: captured
    NEW --> QUALIFYING
    NEW --> HANDED_OVER: qualification failure
    NEW --> OPTED_OUT
    NEW --> DUPLICATE
    QUALIFYING --> SCORED: scoring complete
    QUALIFYING --> HANDED_OVER: failure / review
    QUALIFYING --> CLOSED
    QUALIFYING --> OPTED_OUT
    QUALIFYING --> DUPLICATE
    SCORED --> FOLLOW_UP_SENT: HOT/WARM simulated follow-up
    SCORED --> HANDED_OVER: sensitive / injection / low confidence
    SCORED --> CLOSED: COLD nurture
    SCORED --> OPTED_OUT
    SCORED --> QUALIFYING: clarify/requalify
    SCORED --> DUPLICATE
    FOLLOW_UP_SENT --> QUALIFYING: reply with new info
    FOLLOW_UP_SENT --> SCORED
    FOLLOW_UP_SENT --> FOLLOW_UP_SENT
    FOLLOW_UP_SENT --> HANDED_OVER
    FOLLOW_UP_SENT --> CLOSED
    FOLLOW_UP_SENT --> OPTED_OUT
    FOLLOW_UP_SENT --> DUPLICATE
    HANDED_OVER --> QUALIFYING: reviewer requalifies
    HANDED_OVER --> SCORED
    HANDED_OVER --> FOLLOW_UP_SENT
    HANDED_OVER --> CLOSED
    HANDED_OVER --> OPTED_OUT
    HANDED_OVER --> DUPLICATE
    CLOSED --> QUALIFYING: requalify
    CLOSED --> OPTED_OUT
    CLOSED --> DUPLICATE
    DUPLICATE --> OPTED_OUT
    OPTED_OUT --> [*]: messaging permanently blocked
```

`OPTED_OUT` has no outgoing transitions. A failed qualification moves the lead to `HANDED_OVER` with an open human review and no outreach.

## 5. Deduplication and idempotency

```mermaid
flowchart LR
    In["Incoming enquiry"] --> Idem{"Same idempotency key seen?"}
    Idem -- Yes --> DW["duplicate_webhook<br/>no new lead, no new follow-up"]
    Idem -- No --> Methods["Check: external identity → exact email → exact phone → name+company → contact+message"]
    Methods --> Match{"Strong match?"}
    Match -- No --> New["Create canonical lead"]
    Match -- Yes --> Link["Create source record as DUPLICATE linked to canonical; preserve both messages"]
    Link --> Info{"Reply adds new missing info?"}
    Info -- No --> Skip["Skip qualify/score/route/act; complete run"]
    Info -- Yes --> Req["Requalify canonical lead with combined message; never auto-send another follow-up beyond message limit"]
```

- Idempotency key comes from the `Idempotency-Key` header or a payload hash; a unique database constraint resolves concurrent duplicates.
- Duplicate matches never send a second follow-up. Linked records keep all source messages.
- Weak candidates are stored in audit context but never auto-linked.

## 6. Failure, retry and recovery paths

```mermaid
flowchart TD
    Q["Qualify / Validate / Act"] --> Ok{"Success?"}
    Ok -- Yes --> Next["Continue stages"]
    Ok -- No --> Fail{"Failure type"}
    Fail -- "Live LLM error / invalid JSON / schema error" --> R{"Attempts left?<br/>LLM_MAX_RETRIES + 1"}
    R -- Yes --> Retry["Retry with corrective prompt or backoff"]
    Retry --> Q
    R -- No --> QF["QualificationFailed"]
    QF --> FH["Run failed; later stages skipped; ErrorQueue open; lead HANDED_OVER; review reason qualification_failed; no outreach"]
    Fail -- "Delivery adapter error" --> DF["Message delivery_status failed; ErrorQueue open; lead + message kept; run failed"]
    DF --> Manual["System Health retry or simulate-send: reuses saved message, increments retry_count"]
    FH --> Manual
    Manual --> Limit{"retry_count < MAX_ERROR_RETRIES?"}
    Limit -- No --> Abandon["Error status abandoned; manual handling only"]
    Limit -- Yes --> Result{"Retry succeeded?"}
    Result -- Yes --> Resolve["Error resolved; lead/run updated; no duplicate lead or message"]
    Result -- No --> Open["Error stays open/retrying with updated count"]
```

- **LLM retries:** transient timeout/network/5xx/429 errors retry with exponential backoff up to `LLM_MAX_RETRIES`; authentication/4xx rejection is not retried. Invalid model JSON/schema output triggers a corrective retry within the same attempt budget.
- **Error queue:** each entry records lead ID, run ID, stage, error type, message, status (`open`/`retrying`/`resolved`/`abandoned`), retry count and resolved time. Manual retry is bounded by `MAX_ERROR_RETRIES` and never creates a second lead or second message.
- **API behaviour on failure:** the workflow still returns a structured result with `workflow.status = "failed"` and HTTP 200 (webhook) so the caller can inspect saved state; validation errors are 422, database errors 503, unexpected errors 500 with logging.

## 7. Human review and approval flow

```mermaid
flowchart LR
    Esc["Escalation:<br/>sensitive · prompt injection · low confidence · qualification failure · unclassified"] --> Open["Open HumanReview with original AI classification, score and reason"]
    Open --> Inbox["Human Review page: raw message, extraction evidence, confidence, guardrails"]
    Inbox --> Act{"Reviewer action"}
    Act -- "Correct classification + notes" --> Corr["Record corrected classification; original AI decision kept in review + audit; no automatic message"]
    Act -- "Assign / take over" --> Owner["Set assigned_owner; status HANDED_OVER"]
    Act -- "Resolve" --> Res["review_status resolved; audit entry"]
    Act -- "Requalify / Rescore" --> Req["Re-run deterministic workflow or rescore stored facts"]
    Act -- "Opt-out" --> Block["OPTED_OUT; all automated messaging blocked"]
    Auto["AUTO_SEND_FOLLOWUPS=false"] --> Pending["Outbound message pending_approval"]
    Pending --> Approve["Approve message (does not send)"]
    Approve --> Send["Simulate send: recorded as simulated delivery, lead FOLLOW_UP_SENT"]
```

## 8. Forge Assistant flow

```mermaid
flowchart LR
    Ask["Question + page context + lead_id / run_id"] --> Ctx["Build authorised context from DB for that page only"]
    Ctx --> Live{"Live LLM configured?"}
    Live -- Yes --> Call["Call model with assistant_v1 prompt + JSON context"]
    Call -- OK --> AnswerL["Return answer, mode=live, sources"]
    Call -- Error/empty --> Local["Local help templates from stored data"]
    Live -- No --> Local
    Local --> AnswerH["Return answer, mode=local_help, engine=deterministic_fallback, honest notice"]
```

## 9. Evaluation flow

```mermaid
flowchart LR
    CLI["CLI: python -m evaluation.scripts.run_evaluation --prompt both --dataset v1"] --> DS["Load 36 synthetic cases"]
    DS --> Loop["For each case: fresh in-memory SQLite DB; run real ingest_enquiry per step"]
    Loop --> Checks["Compare classification, routing per step, fields, duplicates, guardrails"]
    Checks --> Metrics["Aggregate accuracy, confusion matrix (rows=actual, cols=predicted), per-class P/R/F1, extraction, routing, duplicates, guardrails, latency, cost"]
    Metrics --> Store["Store EvaluationRun rows in app DB"]
    Metrics --> Files["Write results/run_id_prompt.*, latest*, comparison_latest.*, failure_analysis_latest.md, docs/FAILURE_ANALYSIS.md"]
```

- Every evaluation case runs against a fresh isolated in-memory SQLite database (`sqlite://`, `StaticPool`); the application database is not polluted with lead records.
- Classification metrics use only expected HOT/WARM/COLD cases (33); the 3 guardrail-only cases are excluded from the confusion matrix and checked on routing/guardrails.
- In fallback mode both prompt versions produce identical quality metrics because the fallback extractor does not read prompt text; this is stated in every report.

## 10. Logging and observability

- Structured JSON log events (`log_event`) cover database initialisation, stage start/complete/fail, workflow completion, retries, LLM calls/retries, simulated delivery and evaluation completion. PII masking helpers are used in audit snapshots.
- Per-lead activity feed, audit log (with input/output snapshots), conversations, reviews and workflow stages provide end-to-end traceability in the UI.
- Langfuse environment variables are accepted and shown as configured/not configured only; no trace exporter runs in this build.
