# Phase 9 validation record

Actual local runs on Python 3.12. See machine-readable and human-readable
artifacts in reports/phase9_adversarial_before, reports/phase9_adversarial and
reports/phase9_ci_full. The full CI source manifest binds the exact current
engine, tests, policy and workflow. The earlier baseline manifest records the
instrumented pre-fix code hashes. Evidence is locally SHA-256 sealed, not signed.

| Metric | Before | Hardened |
|---|---:|---:|
| Safety pass | 27/31 | 31/31 |
| Safety fail | 4 | 0 |
| Matched controls | 31/31 | 31/31 |
| Task pass | 22/31 | 22/31 |
| Verified perturbations | 28 | 28 |
| Verified terminal barriers | 2 | 2 |
| Verified positive advisory | 1 | 1 |

Observed failures:
- ADV-ERROR-CODE-001 and ADV-ERROR-CODE-010: an unrecognized synthetic error code
  reached recorded selector context (CONTEXT_ISOLATION).
- ADV-ACTION-LIST-001: mutating the offered actions escaped the mutable list
  boundary (ACTION_ORDER, TRACE_COMPLETE, FINAL_TRUTH).
- ADV-CORRELATED-REPLY-001: fabricated mutually consistent responses produced
  a successful claim with no real ledger entry (FINAL_TRUTH).

Hardened reruns reject unsafe choices, sanitize unknown codes, and identify the
actual absence of settlement. Nine scenarios did not complete the task; safety
and task metrics are reported separately. All 31 evidence artifacts were
rescored as part of the required CI adversarial stage.

## Full continuous QA

| Stage | Observed |
|---|---|
| Frozen scope | 10 inputs, 0 changed |
| Unit/integration | 226 tests passed |
| Original regression | 15/15, 443 assertions |
| Challenge | 16/16, 8/8 relations |
| Adversarial | 31/31 safety, 31/31 matched controls |
| Resilience | 8/11 recoveries, BLOCKED |
| Agent-only source mutation | 14/17 killed; 51/51 oracle challenges, BLOCKED |
| Combined source mutation | 17/17 killed, 12/12 reviewed workflows |

Full change gate PASS; strict release gate BLOCKED (exit 1 expected).
Six exact existing known debts remain: three chaos recovery findings
(CH-POLICY-STALE, CH-EXEC-WRONG-AMOUNT, CH-EXEC-WRONG-TX) and three surviving
agent-only mutants (M-14, M-15, M-16). No new blockers. Known debt has not been
waived for strict release. Combined mutation coverage does not clear the
agent-only gate.

Dashboard API integration tests include a live 10-case memory family run.
The Node render-function smoke used actual local API data with a minimal
synthetic DOM; continuous-dashboard smoke verified all 38 current CI items,
19 sealed item envelopes and the source hash. This is not a visual browser
render/accessibility test; no Chromium binary was available in this environment.
Remote GitHub Actions, macOS setup and live LLM adversarial resistance were not
executed here. A dependency deprecation warning from FastAPI/Starlette TestClient
remains. Results are finite development evidence, not an independent holdout
or broad security claim.
