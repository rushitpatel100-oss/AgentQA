# Phase 1 verification — 2026-12-22
**Checkpoint:** backend/API implementation. **PASS for tested backend behaviors only.**

| Evidence | Observed result |
|---|---|
| Unit policy tests | 9 passed |
| Service/integration tests | 17 passed |
| API/contract checks | 25 passed |
| Total base suite | 51 passed, 0 failed, 0 errors |
| Repeated concurrency tests | 20 iterations each of 2 test methods; 40/40 successful additional executions |
| Live localhost HTTP Uvicorn smoke test | PASS |
| CLI demonstration | PASS; one actual synthetic ₹2,500 ledger entry after 3 execution requests |
| Secret check | Synthetic bearer token absent from persisted state in tested use |
| ZIP integrity / portable setup script syntax | checked prior to delivery; setup install itself not run on Mac/Windows |

Executed command: python -m unittest discover -s tests -v. Full output in reports/unittest_phase1.txt. Live smoke JSON in reports/live_http_smoke.json. Demo JSON and compatibility warning in reports/.

Environment: Python 3.12.16 on build container (Linux). Direct dependencies: fastapi 0.141.1, pydantic 2.13.4, httpx 0.28.1, uvicorn 0.52.1, jsonschema 4.26.0.

## Limitations
pytest and pytest-cov unavailable and pip install attempt could not resolve them; unittest runner actually executed. Same TestCase classes should be discoverable by pytest but pytest was not run. No coverage percentage measured. Starlette TestClient deprecation warning for httpx is recorded; live HTTP smoke passed independently. Direct dependencies pinned, transitive environment not fully locked, setup not verified on macOS/Windows. Hand-authored contract response schema samples and all implemented route/operation IDs checked; not exhaustive full OpenAPI conformance testing.

18 of 24 initial case specs have matching direct backend test checks (not full scenario execution). Remaining six require the fault injection or evaluator layer. No model, tool-calling AI agent, external MCP, automated benchmark, dashboard or autonomous QA workflow implemented. No real payment or paid LLM use. Backend demo replay checks are NOT fault injection. The test-only SQLite abort validated atomic rollback, not a dropped HTTP response.
