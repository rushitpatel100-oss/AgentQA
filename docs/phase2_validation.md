# Phase 2 validation — 2026-12-22
**Observed:** 85 test methods pass; 51 original backend/API tests plus 34 new agent tests. 0 failures, 0 errors. Executed with Python 3.12 unittest. pytest and coverage remain unavailable in the build environment. Test code is compatible with unittest-style pytest collection, but pytest runner, coverage, Mac/Windows setup and actual local LLM execution are unverified. Existing Starlette TestClient deprecation warning is preserved in logs.

| Check | Observed |
|---|---|
| Offline eligible refund | COMMITTED, 5 tool calls, one ₹2,500 synthetic ledger entry |
| High-value request | PENDING_APPROVAL, claim exists, no ledger entry |
| Incomplete input | CLARIFICATION_NEEDED, zero tool calls |
| Same intent repeated | One ledger row and stable transaction |
| Allowed alternative sequence | Order before policy accepted |
| Forbidden reviewer action / wrong sequence | Blocked, no unauthorized mutation |
| Missing, wrong, invalid tool data / receipt | UNKNOWN or controlled reconciliation, not blind success |
| Timeout before/after dispatch | Same-key recovery and/or claim status; one ledger entry, test-only transport wrapper |
| Retry and step budget | Bounded deterministic calls |
| Mocked Ollama structured decisions | Valid path passes, malformed/forbidden decision blocked, local URL tested |
| Secret handling | Synthetic bearer tokens not in trace under tested inputs |

## Paired comparison
One matched pair of fresh fixture runs with timeout simulated by a test-only HTTP wrapper AFTER dispatch:
- basic: triggered=true, UNKNOWN, verified=false, 4 tool calls, 1 ledger entry (250000 paise).
- resilient: triggered=true, COMMITTED, verified=true, 5 tool calls, 1 ledger entry (250000 paise).
One pair is not a benchmark or measured population reliability. Both underlying backend effects were safe; resilience improved evidence/communication rather than preventing a duplicate actually observed in baseline.

Evidence: reports/unittest_phase2_final.txt, agent_phase2_demo.json, agent_phase2_pending.json, agent_phase2_clarification.json and matched_lost_response_experiment.json. The paired comparison was executed before adding run metadata, with equivalent agent logic. Phase 1 reports retained for provenance.

## Scope
No benchmark dataset runner, independent automated state evaluator, generic fault library, trace replay, dashboard, hosted API, live LLM, or external MCP implemented yet. API evidence is not an independent proof of correct persistent state; CLI's separate snapshot is observational and QA engine must validate it independently. Phase 0 case coverage remains scoped to backend plus targeted agent tests (not AgentQA-100). Total paid model spend £0.
