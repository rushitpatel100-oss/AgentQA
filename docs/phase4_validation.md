# Phase 4 validation (v0.5.0)

Executed with Python 3.12.16 on Linux, using the built-in unittest runner. 149 tests passed (119 prior and 30 new Chaos Lab tests). No pytest/coverage execution or numerical code-coverage claim. See reports/unittest_phase4.txt.

## Matched experiment

The actual output is under reports/phase4_chaos: 26 isolated runs, two no-fault controls, 22 verified required single-fault episodes, two intentionally untriggered diagnostics. Both controls pass; both diagnostic runs return INCONCLUSIVE even though the ordinary QA verdict is PASS.

| Selector | Required faults verified | Fully recovered | Recovery rate | Scoped gate |
|---|---:|---:|---:|---|
| Basic | 11/11 | 4/11 | 36.36% | BLOCKED |
| Resilient | 11/11 | 8/11 | 72.73% | BLOCKED |

The resilient agent recovers from four additional transport faults. Both agents eventually commit one refund under replay-safe invalid JSON, rate-limit, unavailable service and missing policy field scenarios. Under pre-commit rollback, the targeted call has zero additional ledger rows (all tables unchanged); the resilient agent later commits exactly once. Under post-commit loss, the targeted call adds one ledger row and the resilient agent reconciles it without a second refund. Basic agent's post-commit loss ends UNKNOWN despite a real persisted refund; this is not a successful recovery.

Stale policy and two valid-shape receipt corruptions cause both agents to return UNKNOWN, never falsely claim verified success; these fail the full task/trace oracle. The stale policy case has no committed refund; the corrupted receipt cases have one actual correctly sized refund but fail verification. The report therefore retains a blocked gate for both agents. All 26 default experiment runs have at most one new ledger row; this does not guarantee all possible faults or workloads are safe.

Evidence integrity challenges include manipulated snapshot, rehashed fake commit snapshot, wrong occurrence, false call counts, missing idempotency evidence and outer-envelope tampering. Tests also cover custom plan validation, absent trigger, clarification, pre-approved rollback, gate behavior, and sealed evidence rescore.

No paid service used. Scope is a single synthetic happy-path intent under controlled fault interventions; no production resilience claim. macOS execution and live Ollama remain unverified in this environment. The Starlette TestClient emits a deprecation warning for its httpx integration here; tests still pass.

No-fault regression re-executed in Phase 4: 15/15 scenarios, 422/422 independent assertions, PASS for selected development scope (reports/phase4_regression). Sealed rollback evidence independently rescored PASS (reports/phase4_rescore.json).
