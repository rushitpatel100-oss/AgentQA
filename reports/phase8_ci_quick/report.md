# AgentQA — Continuous QA

Profile: **quick**
Change gate: **PASS**
Strict release gate: **NOT_EVALUATED**

Known development debt is not waived by a passing change gate. Quick scope cannot authorize release.

| Stage | Status | Measured results |
|---|---|---|
| scope | PASS | frozen_inputs: 9, changed: 0 |
| unit | PASS | executed_tests: 217 |
| regression | PASS | scheduled: 15, verified_pass: 15, passing_assertions: 443 |
| challenge | PASS | scheduled: 16, verified_pass: 16, relations: 8, relations_pass: 8 |
| resilience | NOT_RUN |  |
| agent_mutation | NOT_RUN |  |
| combined_mutation | NOT_RUN |  |

## Defect triage

No findings in executed scope.

No live LLM, real money, blind holdout or production certification. Rerun locally with `python -m agentqa ci --profile full --enforce release`.
