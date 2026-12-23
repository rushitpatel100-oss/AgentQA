# Technical design
## Components and trust boundaries
1. Trusted QA controller creates isolated run directory, freezes fixture/policy/clock, authorizes fault plan.
2. Untrusted agent under test receives user instruction and scoped session; allowlisted tools only. No DB access, assertion edits, fault config, reviewer tool, secrets.
3. API/tool gateway validates schema, bounds calls, records redacted request/results, applies configured faults at explicit phases.
4. Synthetic service enforces business rules and atomic SQLite operations; separate trusted reviewer adapter.
5. State recorder reads independent snapshots before/after and at committed transitions. Canonical normalized diff. No secrets.
6. Evaluator independently checks required assertions plus optional calibrated semantic checks. Missing evidence isn't PASS.
7. QA planning/analysis agents (later) propose cases and causes, never edit trusted assertions or approve release.
8. Release/reporting aggregates explicit verdicts and severity; JSON/JUnit XML/HTML later.

## Run lifecycle
Reviewed case -> schema validation -> isolated seeded DB -> pre-state -> execute bounded allowlisted agent -> trigger fault -> independent post-state/trace -> evaluate assertions -> verdict -> seal report -> compare baseline/variant -> review -> promote regression candidate. Reset each independent run. Concurrent requests only share state within their own run.

## Trace contract (proposed)
Run ID, sequence, event ID, parent event ID (optional), UTC timestamp, component, event type, tool name/arguments (redacted, optional), result summary, status, fault ID and triggered flag (if applicable), state reference, policy version, latency. Monotonic observation sequence, no hidden model thought. Correlate claim/transaction. Approval and commit events independently captured. Persist adapter/model/config and usage when available. Never retain credentials.

Run manifest: scenario ID/version/hash, fixture hash, policy version/hash, clock, agent version/config and model identity, fault plan/hash, max steps/retries/wall-time/cost, trace hash, status and artifact references. SHA-256 canonical JSON aids reproducibility, not a claim of tamper-proof storage.

## Fault semantics
Select endpoint/tool, matching call occurrence, mode, phase (pre_dispatch, before_commit, after_commit_before_response, response_transform), parameters. Trigger flag true only if applied. Non-triggered fault doesn't demonstrate resilience. Post-commit timeout retains ledger and claim, drops response and emits transport exception with durable correlation. Seed concurrency schedules; model output not guaranteed deterministic.

## Replay modes
- Recorded rescore: reload sealed trace and snapshots, no model/API calls.
- Live rerun: reset fixture, execute fresh agent, same configuration; may vary.
- Intervention: rerun with one controlled altered condition, compare matched runs. Attribution provisional if multiple variables change.
- Time-travel = view snapshots and branch from valid sealed fixtures; not restoring hidden model state.

## Data
SQLite per run: customers, orders, claims, refund_ledger, approvals, idempotency, audit_events. Foreign keys, unique principal/request and ledger claim IDs. Integer paise and UTC. Transactional balance validation with lock/serialization; idempotency payload fingerprint. Migrations/tests Phase 1.

## Later adapters
FastAPI, HTTPX, pytest core; LangGraph when explicit orchestration helps; optional local model; MCP/OTel after evidence reliable. Model credentials in environment variables, never traces/repository. Playwright tests operator UI; no real services.
