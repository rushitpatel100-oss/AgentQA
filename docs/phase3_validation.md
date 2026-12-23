# Phase 3 verification — 2026-12-22
**Observed on Python 3.12 with unittest:** 119 test methods passed: 51 original backend, 34 agent, 34 QA engine. Zero failures/errors in final suite. No pytest/coverage installation, Mac/Windows test or real Ollama/model run. No paid model calls.

| Development batch | Result |
|---|---|
| Required cases | 15/15 PASS, 0 FAIL, 0 INCONCLUSIVE, 0 ERROR |
| Per-case assertion checks | 422/422 PASS |
| Gate | PASS (selected local development scenarios only) |
| Recorded rescore | Identical complete verdict to stored QA-RF-001 report |
| Preliminary oracle sanity challenges | 10/10 matched expected verdict: 3 valid PASS, 5 known-invalid FAIL, 2 missing evidence INCONCLUSIVE |
| Controlled matched timeout pair | basic FAIL / resilient PASS; both had exactly one ₹2,500 committed transaction |

During initial execution the evaluator falsely failed QA-RF-011: comparing a changed claim key list against a tuple mislabeled valid approved-to-committed transition as unrelated. Corrected normalized key comparison and added explicit regression test test_valid_preapproved_claim_transition. This is a resolved evaluator bug, not a backend or agent failure. Subsequent batch and final tests pass. 422 checks are per-scenario assertions, not distinct unit tests. Ten preliminary challenges are synthetic developer-authored artifact sanity checks, not full verifier mutation testing or population metrics. All data are synthetic.

Evidence:
- reports/unittest_phase3.txt: observed automated test output.
- reports/phase3_development/: recorded development batch (each case includes sealed evidence and verdict). Includes JUnit XML.
- reports/phase3_evaluator_challenges.json: expected/observed oracle sanity cases.
- reports/phase3_comparison/: matched timeout pair with raw evidence and verdicts.
- reports/phase3_warnings.txt: existing TestClient deprecation warning.

Timeout comparison uses a test-only wrapper that actually drops one successful execute response after dispatch. The basic agent honestly stops with UNKNOWN, so task outcome fails against expected COMMITTED; database checks pass. Resilient agent queries the claim and succeeds, with exactly one extra tool call. Do not imply duplicate payments happened in the basic run. Generic configurable chaos instrumentation and fault audit are next phase.

Limitations: 15 curated development cases, not AgentQA-100 or held-out model evaluation. Assertions and test cases are design choices, developer-authored and not independently human reviewed beyond the project collaboration. JSON SHA-256 hashes are integrity checks, not proof of authenticity. Rescore is deterministic for saved evidence, not live-model or environment replay. Missing evidence is inconclusive, malformed/tampered envelope rejected. Agent and verifier share a Python process, not a hardened sandbox. Semantic message grading and fault trigger validation expanded later.
