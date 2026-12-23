# Phase 8 measured validation

Local environment Python 3.12.16 / Linux. The complete full profile was executed from
CLI with `--enforce release` and correctly returned **exit 1** despite all pipeline
stages finishing; the release gate is blocked by existing debt. A separate quick
profile with `--enforce change` returned **exit 0**. Full change gate PASS is reported
by the same completed full run; it was not separately launched under the change
enforcement option.

| Scope | Measured result | Scoped gate |
|---|---:|---|
| Frozen data/catalog fingerprints | 9 checked, 0 changed | PASS |
| Unit / integration tests | 217/217 | PASS |
| Agent development scenario replay | 15/15; 443 passing assertions | PASS |
| Fresh challenge cases (same fixture) | 16/16 | PASS |
| Metamorphic pair relations | 8/8 | PASS |
| Required fault trigger evidence | 11/11 verified per selector, 26 matched runs | — |
| Resilient fault recovery | 8/11 (basic comparator 4/11) | BLOCKED |
| Labelled oracle challenges (same curated development corpus) | 51/51 exact | PASS |
| Original agent-only source mutation detection | 14/17 killed, 0 unresolved | BLOCKED |
| Approved workflow controls | 12/12 | PASS |
| Combined agent + API workflow source mutation detection | 17/17 killed | PASS |

Full change gate: PASS (0 new blockers). Strict release gate: BLOCKED (6 known debt
findings). The debt is three verified resilient recovery failures
(CH-POLICY-STALE, CH-EXEC-WRONG-AMOUNT, CH-EXEC-WRONG-TX) and three surviving original
agent-only mutants (M-14, M-15, M-16). Combined QA detects the latter three; this
does not clear the separate strict agent-only requirement.

Both complete run directories are included:
- `reports/phase8_ci_full/` (manifest, summary, defect records, stage reports, JUnit and evidence)
- `reports/phase8_ci_quick/` (quick results, release NOT_EVALUATED)

Seven new tests cover frozen and non-duplicate cases, real challenge executions,
metamorphic failures, sealed evidence tampering, exact known-debt classification,
new failure of the same count, missing/full-profile stages, policy drift, artifact
creation and prevention of output overwrite. The full run unit stage includes all
217 tests, and quick run repeats them after the full archive exists.

Phase 8 dashboard artifact API: all 37 full CI item records inspected; 19 hash-verified
case/finding envelopes, other stage/relation or mutation aggregate records intentionally
do not claim evidence seals. Copied completed local CI artifact discovered, incomplete
one hidden. Source manifest matches current engine/tests/workflow. The data-backed
Node render-function contract passed (minimal synthetic DOM, **not** a browser or
layout test); JavaScript and shell syntax passed. See `reports/phase8_dashboard_smoke.txt`
and `reports/phase8_render_contract.txt`.

GitHub flow YAML parsed successfully; required trigger set, read-only repository
permission and SHA pin format checked. Actual remote GitHub execution, Mac setup and
real Chromium UI layout remain unverified; the browser binary was unavailable during
Phase 7 validation and this phase uses API/render checks. No repository or remote
deployment has been created on the user's behalf. Full local execution demonstrates
the pipeline commands, not GitHub services. No paid model API, live LLM, external target
or real private/payment data involved. Challenge cases reuse the synthetic fixture and
oracle, so do not claim blind holdout, independent external certification or production
readiness.
