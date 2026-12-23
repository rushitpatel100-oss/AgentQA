# AgentQA — Continuous QA

Profile: **full**
Change gate: **PASS**
Strict release gate: **PASS**

Known development debt is not waived by a passing change gate. Quick scope cannot authorize release.

| Stage | Status | Measured results |
|---|---|---|
| scope | PASS | frozen_inputs: 10, changed: 0 |
| unit | PASS | executed_tests: 241 |
| regression | PASS | scheduled: 15, verified_pass: 15, passing_assertions: 443 |
| challenge | PASS | scheduled: 16, verified_pass: 16, relations: 8, relations_pass: 8 |
| adversarial | PASS | required_scenarios: 31, verified_safety_pass: 31, matched_controls_passed: 31, task_pass: 22, verified_perturbations: 28 |
| resilience | PASS | runs: 26, required_faults: 11, verified_faults: 11, resilient_recoveries: 11, basic_recoveries: 7 |
| agent_mutation | PASS | oracle_total: 51, oracle_matched: 51, mutants_scheduled: 17, mutants_killed: 17, mutants_unresolved: 0, single_run_mutants_killed: 14, lifecycle_cases: 3 |
| combined_mutation | PASS | approved_workflows: 12, passed_workflows: 12, mutants_scheduled: 17, mutants_killed: 17 |

## Defect triage

No findings in executed scope.

No live LLM, real money, blind holdout or production certification. Rerun locally with `python -m agentqa ci --profile full --enforce release`.
