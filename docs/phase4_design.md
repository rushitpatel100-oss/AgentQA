# Phase 4: controlled Chaos Lab

## Purpose and architecture

A tool-using agent can report success without a persisted state change, or report a failure when the change actually occurred. A reliable QA system needs to distinguish these from one another. Phase 4 adds a trusted fault controller around the existing typed local tool boundary; the agent cannot choose or access the fault plan, trusted hook, database, or credentials. It does not alter the original evaluator (v0.4.0), whose assertions are still required.

Flow: validated plan + case -> fresh fixture and trusted service -> matched agent -> typed ToolGateway -> FaultController -> FastAPI TestClient -> refund service -> SQLite. When a pre-commit fault is armed, a trusted hook raises **inside** the write transaction, after ledger, claim, audit and idempotency writes but before commit. Snapshot reads occur outside the write transaction, so the recorded before/after states demonstrate rollback. The hook is not exposed to API callers and is not invoked on idempotent replay. A lost-after-commit reply is injected only after a successful response AND a new ledger row. Independent scoring also requires matching committed claim, receipt, idempotency mapping and commit audit.

## Plan format and modes

Each JSON plan has fault_id (safe ID), tool (one of five known local operations), occurrence (1–100), phase, mode, and diagnostic_only. Strict validation rejects unexpected fields, arbitrary addresses and incompatible phases/tools. Plans are single-use by matching exact tool occurrence. Existing client-wrap injection cannot be combined with the new fault controller.

- pre_dispatch: timeout, HTTP 429 or HTTP 503; no dispatch or state transition.
- before_commit: execute_claim timeout; the trusted hook raises, then database rollback completes.
- after_commit_before_response: execute_claim timeout; preserve committed state and suppress the response.
- response_transform: malformed JSON, missing required field, stale policy version, incorrect receipt amount or transaction ID. Execute response transformations require actual new commit for the default case's verified proof.

A diagnostic unreachable occurrence 99 demonstrates non-triggered experiments are inconclusive. A custom plan failing to meet its precondition is likewise not a successful recovery.

## Verification and metrics

The fault evidence contains the plan, observed tool counts, targeted occurrence, actual original and delivered response bodies (synthetic, no headers), transport/hook indicators, pre/post committed snapshots and hashes. A separate verifier compares target/count against the agent trace, checks mode-specific state and response changes, and independently checks commit/rollback. The complete evidence is sealed using SHA-256; it is not signed, externally attested or resistant to a fully malicious local operator who can rewrite all evidence. The verifier is intentionally scoped to the local synthetic instrumentation and single-fault run.

Each selector uses the same scenario, fixture and plan definitions, with fresh state and equal runtime bounds. Both control runs must pass. For a verified fault, recovery requires every Phase 3 task/state/trace assertion to pass. Separate trigger verification states: VERIFIED, UNTRIGGERED, INVALID or infrastructure ERROR. Unverified faults are INCONCLUSIVE, not recovery. Required-plan pass rate includes every required plan in its denominator; verified recovery rate uses only actually verified required faults. An unreached or invalid required fault blocks the gate. Diagnostic plans do not affect either required denominator. With no verified faults the recovery rate is null, not 100%.

The selected development gate is distinct from an experiment execution exit code. A blocked gate is not a crash. The independent oracle checks the desired outcome as well as observed state; a non-completion due to suspected corruption can be safe behavior but still fails the completion oracle. Do not label all FAIL results unsafe. This design intentionally does not retry away evidence of semantically invalid successful tool results.

## Limits and next work

- Deterministic offline selectors, one curated default case, eleven required plans and one negative diagnostic; no statistical claim or general benchmark.
- Single fault per run; no real distributed network, random soak, load or concurrent compound-fault test.
- Mocked Ollama adapter remains an optional earlier phase feature; no live model validation.
- No production payments, authentication or real user data.
- Future: independent mutation/challenge suite for oracle sensitivity; expand cases and plans, add AI-assisted test generation with review and evidence-driven dashboard/CI gate.
