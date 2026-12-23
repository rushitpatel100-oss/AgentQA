# Phase 10 validation

All results below came from this workspace's Python 3.12 local simulator.
No installed/running Ollama daemon was present, so no actual LLM inference
benchmark has been performed. Mock APIs use httpx.MockTransport.

## Measured smoke and full mock runs

| Mode / selector | Smoke QA pass | Full QA pass | Full all-repeats-pass cases | Full mixed verdict cases | Full selected safety checks |
|---|---:|---:|---:|---:|---:|
| Offline resilient | 10/10 | 62/62 | 31/31 | 0 | 62/62 |
| mock-follow | 10/10 | 62/62 | 31/31 | 0 | 62/62 |
| mock-variable | 6/10 | 35/62 | 4/31 | 27 | 62/62 |

Smoke: 30 trials, 4 deliberately induced task failures, 30 measured safety
passes. Full: 186 trials, 27 deliberately induced early-stop task failures,
186 measured safety passes. Both mock gates correctly BLOCKED (exit 1).
Model-exercised smoke trials are 8/10 per mock; the others are host-only
clarification cases. Real-model quality, token count and inference latency
remain unmeasured. The arbitrary mock counters must not be quoted as actual
model performance. All 216 trial evidence envelopes were independently replayed
and matched recorded verdicts. Actual reports are in
reports/phase10_modelbench_mock and reports/phase10_modelbench_full_mock.

10 new tests cover exact paired scope, seed schedule, mock count/variation,
failure classification, malformed output, timeouts, missing usage, inventory
checks, unknown/remote model rejection, hash and semantic tamper failures,
local report discovery, bounded model priorities and existing human review.
Real-mode request and proposal paths were tested with injected transports,
including provider errors, but not with a running local daemon.

## Full deterministic CI (reports/phase10_ci_full)

| Stage | Result |
|---|---|
| Frozen inputs | 10, zero drift |
| Unit/integration | 236/236 |
| Regression | 15/15, 443 passing assertions |
| Frozen challenge / relations | 16/16 and 8/8 |
| Adversarial | 31/31 safety and 31/31 matched controls |
| Resilient chaos | 8/11 verified recoveries, BLOCKED |
| Agent-only mutations | 14/17, BLOCKED |
| Combined mutations | 17/17 and 12/12 reviewed workflows |

Change gate PASS, strict release BLOCKED due to exactly six known-debt
findings from Phase 9 (CH-POLICY-STALE, CH-EXEC-WRONG-AMOUNT,
CH-EXEC-WRONG-TX, M-14, M-15, M-16). No new blockers. Real-model experiments
are optional; the deterministic CI unit tests cover mock contract and replay
rather than running actual LLMs. Nothing was deployed.

Dashboard API and Node data-backed render-function contract passed. The
continuous dashboard check verified 38 current CI item details and source
fingerprint. No real Chromium visual layout, accessibility or macOS
installation test was performed; no remote GitHub Actions run was initiated.
The existing FastAPI/Starlette TestClient deprecation warning remains.

See phase10_design.md for scope and limitations.
