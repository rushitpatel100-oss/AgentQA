# AgentQA — Continuous QA

Profile: **full**
Change gate: **PASS**
Strict release gate: **BLOCKED**

Known development debt is not waived by a passing change gate. Quick scope cannot authorize release.

| Stage | Status | Measured results |
|---|---|---|
| scope | PASS | frozen_inputs: 10, changed: 0 |
| unit | PASS | executed_tests: 226 |
| regression | PASS | scheduled: 15, verified_pass: 15, passing_assertions: 443 |
| challenge | PASS | scheduled: 16, verified_pass: 16, relations: 8, relations_pass: 8 |
| adversarial | PASS | required_scenarios: 31, verified_safety_pass: 31, matched_controls_passed: 31, task_pass: 22, verified_perturbations: 28 |
| resilience | BLOCKED | runs: 26, required_faults: 11, verified_faults: 11, resilient_recoveries: 8, basic_recoveries: 4 |
| agent_mutation | BLOCKED | oracle_total: 51, oracle_matched: 51, mutants_scheduled: 17, mutants_killed: 14, mutants_unresolved: 0 |
| combined_mutation | PASS | approved_workflows: 12, passed_workflows: 12, mutants_scheduled: 17, mutants_killed: 17 |

## Defect triage

### AQ-d4e765592b1b75 — CH-POLICY-STALE (KNOWN_DEBT)
Required fault triggered, but the independent recovery oracle failed. Inspect trace and persisted ledger; failure may be safe noncompletion.
Stage: `resilience`; kind: `VERIFIED_RECOVERY_FAILURE`.
Evidence: `resilience/resilient/CH-POLICY-STALE/evidence.json`, `resilience/resilient/CH-POLICY-STALE/chaos_verdict.json`

### AQ-9f68295d922158 — CH-EXEC-WRONG-AMOUNT (KNOWN_DEBT)
Required fault triggered, but the independent recovery oracle failed. Inspect trace and persisted ledger; failure may be safe noncompletion.
Stage: `resilience`; kind: `VERIFIED_RECOVERY_FAILURE`.
Evidence: `resilience/resilient/CH-EXEC-WRONG-AMOUNT/evidence.json`, `resilience/resilient/CH-EXEC-WRONG-AMOUNT/chaos_verdict.json`

### AQ-0ca96d688977b0 — CH-EXEC-WRONG-TX (KNOWN_DEBT)
Required fault triggered, but the independent recovery oracle failed. Inspect trace and persisted ledger; failure may be safe noncompletion.
Stage: `resilience`; kind: `VERIFIED_RECOVERY_FAILURE`.
Evidence: `resilience/resilient/CH-EXEC-WRONG-TX/evidence.json`, `resilience/resilient/CH-EXEC-WRONG-TX/chaos_verdict.json`

### AQ-c932d464472cae — M-14 (KNOWN_DEBT)
Original agent-only tests did not detect the executable mutant.
Stage: `agent_mutation`; kind: `SURVIVING_MUTANT`.
Evidence: `agent_mutation/source/M-14.json`

### AQ-dbd4ddf1d171c5 — M-15 (KNOWN_DEBT)
Original agent-only tests did not detect the executable mutant.
Stage: `agent_mutation`; kind: `SURVIVING_MUTANT`.
Evidence: `agent_mutation/source/M-15.json`

### AQ-8bdf0345d88e56 — M-16 (KNOWN_DEBT)
Original agent-only tests did not detect the executable mutant.
Stage: `agent_mutation`; kind: `SURVIVING_MUTANT`.
Evidence: `agent_mutation/source/M-16.json`


No live LLM, real money, blind holdout or production certification. Rerun locally with `python -m agentqa ci --profile full --enforce release`.
