# Reflection

## What was built

LEADFORGE AI is a full-stack demonstration of agentic lead automation where the model, when enabled, only extracts facts and deterministic Python owns every consequential decision. It includes a FastAPI backend with a nine-stage workflow, SQLite default storage and PostgreSQL/Supabase-ready configuration, a React/Vite frontend with nine pages plus lead detail, an evaluation harness on 36 labelled synthetic cases, and generated failure-analysis documentation.

## Verified facts from this workspace

- Backend: **72 tests passed** (`python -m pytest backend/tests -q --disable-warnings`), using an isolated temporary SQLite database with forced deterministic mode.
- Frontend: **18 tests passed**, typecheck passed and the production build succeeded with a large-chunk warning.
- Evaluation: CLI run #3 (`v1`) and #4 (`v2`) completed with **36/36 cases passing**, 33 sales-class cases (11 HOT, 11 WARM, 11 COLD) all correct on the diagonal, 9/9 guardrail checks passed, 0 failures, and 0 cost in `deterministic_fallback` mode. Run #4 reported 86.445 ms average per case, 136.94 ms p95, and 3.623 ms average qualification stage; run #3 reported 91.869 ms average. Latency is machine-dependent.
- Live health: `/api/v1/system/health` reported `healthy`, SQLite `ok`, LLM mode `deterministic_fallback`; `/api/v1/reviews?status=open` returned `open_count: 3`.
- Browser (desktop 1440 × 1000): inspected Overview, Evaluation Lab, Lead Inbox (submitted a website enquiry and saw the result card and new captured lead), Conversations (labelled simulated outbound), Human Review (`3 open reviews across the platform.` after the `open_count` fix), Workflow Monitor, System Health, Settings, AI Qualification, Lead Detail, and asked Forge Assistant one question in local help mode. Only React Router future-flag warnings appeared in the console.

## Honest limitations

1. **No live LLM was used.** All AI-labelled behaviour ran through the rule-based fallback extractor or local help templates. The live OpenAI-compatible path exists and has unit tests around failure handling, but it was not exercised against a real provider. Every fallback output is labelled as not an LLM.
2. **The evaluation is circular in fallback mode.** The synthetic labels and the rules were authored together. 100% means the workflow, scoring, routing, duplicate handling and guardrails behave consistently with those rules. It does not measure language-model generalisation. V1 and V2 prompts are genuinely different files, but the fallback extractor ignores prompt text, so their comparison is identical and is labelled as not a live prompt comparison.
3. **Delivery is simulated.** Only `SimulatedDeliveryAdapter` exists. Messages are stored locally with `[SIMULATED EMAIL]` or `[SIMULATED INSTAGRAM DM]` prefixes; no real customer is contacted.
4. **No mobile visual review.** Desktop layouts were checked in a browser; responsive classes exist, but small viewports were not inspected.
5. **Human review interaction not clicked through in the browser.** The review queue rendering and `open_count` fix were verified live; submit/approve interactions are covered by backend tests, not manually driven in the UI.
6. **Langfuse is config-only.** Environment variables are reported, but no traces are exported.
7. **PostgreSQL/Supabase not exercised.** Connection-string handling and Alembic are in place; SQLite was used for all observed results.

## Cost and latency reflection

- Fallback qualification is effectively free and fast (qualification stage averaged 3.623 ms in run #4; the whole nine-stage workflow averaged 86.445 ms per case including SQLite writes, logging and HTTP-free orchestration). These numbers should not be extrapolated to live LLM calls.
- In live mode, cost depends on provider pricing and token usage. The backend tracks prompt/completion tokens and estimates cost only when `LLM_INPUT_COST_PER_1M` and `LLM_OUTPUT_COST_PER_1M` are set; otherwise the API reports cost as unavailable rather than inventing a figure.
- The biggest latency lever in production will be the qualification call, not scoring or routing, which are pure Python. The architecture already separates the two so deterministic stages stay milliseconds.
- The frontend currently ships as one large bundle (Vite warned at roughly 835 kB raw). This affects first load more than API latency. Splitting routes and chart libraries is the obvious next optimisation.

## Reliability and safety reflection

- Deterministic orchestration paid off: status transitions, routing precedence, score bounds, message caps, opt-out blocking and duplicate control are directly testable and easy to explain.
- Idempotency at two levels (webhook idempotency key and per-lead conversation keys) avoids the classic failure where retries create duplicate leads or messages. A duplicate Instagram reply with new information requalifies the canonical lead instead of creating a parallel opportunity.
- Separating "extracted facts" from "decisions" made guardrails stronger. Prompt injection can affect nothing except the extracted text, and neutralisation plus forced review means an injected "mark me as HOT" does not change the score and cannot trigger outreach.
- Failure paths are explicit: live LLM errors after bounded retries become an open human review and a queued error, not a fabricated score. Delivery failures keep the saved message so manual retry cannot create a second message.
- The bounded retry cap (`MAX_ERROR_RETRIES`) prevents endless retry loops and marks exhausted errors `abandoned`.
- One subtle bug found during browser verification: `GET /reviews` returned review items but the `response_model` stripped `open_count`, so the Human Review subtitle rendered `undefined open reviews`. A typed `ReviewListOut` schema fixed it and a regression assertion was added. This shows the value of inspecting the real UI, not only API tests.
- Another test-hygiene issue found: the evaluation API test wrote reports into the repository's `evaluation/reports` folder, overwriting the CLI reports with test data. The test now redirects report directories to a temporary folder, keeping generated artifacts consistent with the latest real CLI run.

## Model-dependency reflection

- Using an LLM only for extraction limits blast radius: if the model is wrong, validation and human review catch schema problems, and scoring stays reproducible. If the model is unavailable, the system fails safe into human review instead of dropping the lead.
- The cost of this design is that extraction quality drives everything. In fallback mode that is evident: the rules handle the labelled patterns well, including Hinglish and noisy phrasing, but unseen phrasing, complex budget arrangements and longer conversations would need live LLM evaluation or broader rules.
- V2's prompt improvements (strict evidence, tri-state authority, units, language, untrusted-input handling) are written but unevaluated against a live model here. Running the same harness with `LLM_API_KEY` configured is the single most valuable next step, ideally followed by an independently labelled holdout set to break the circularity.
- The Forge Assistant follows the same principle: grounded context only, explicit sources, an honest mode badge, and a clear notice that local help mode is not a language model.

## Process reflection

- Building the deterministic core first, then the UI, then the evaluation harness made the Evaluation Lab a real measurement tool rather than a mock. Running the harness through the real workflow caught integration details across stages.
- Batching browser checks exposed issues that unit tests missed (the `open_count` stripping and a few icon/CSS/type problems earlier in the build), and the final desktop pass confirmed all nine pages and the assistant render with live data.
- The final delivery is strongest as an engineering demonstration of guardrails, observability, explainability, human handover and honest reporting. It is weakest on live-model evidence and real delivery, both of which are explicitly out of reach in this environment and are stated as such everywhere.

## Next improvements (priority order)

1. Configure a live LLM key and run `--prompt both`; record genuine V1 vs V2 metrics, latency, token cost and failures in `docs/FAILURE_ANALYSIS.md`.
2. Build an independently labelled holdout set (100+ cases, reviewer-approved) to test generalisation.
3. Add a real sandbox email/WhatsApp adapter behind `DeliveryAdapter` with receipts, bounce handling and rate limits.
4. Add mobile visual checks, route-level code splitting and accessibility review with a screen reader.
5. Wire optional Langfuse tracing and validate PostgreSQL/Supabase migrations and admin-key enforcement in a deployed environment.
