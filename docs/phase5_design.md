# Phase 5 — Mutation Lab and QA evaluator reliability

## Purpose

A green scenario suite is not proof that the evaluator catches defective behavior. This milestone separates two questions: can the oracle recognize a known faulty outcome from recorded evidence, and can the actual end-to-end scenario suite expose real deliberately introduced code defects? Both use fictional NovaCommerce data only.

## Labelled evidence corpus

Challenge specifications are fixed code with expected PASS, FAIL or INCONCLUSIVE independent of the evaluator output. Base evidence is produced by actual isolated runs; controlled counterfactual changes to evidence are synthetic and labelled as such. All 15 development cases, alternate lookup order, rollback recovery, lost-after-commit recovery and rate-limit recovery are valid controls. Other challenges modify state, trace, authorization, audit, idempotency, tool response or evidence completeness. The integrity negative control leaves a stale manifest digest; other counterfactuals deliberately recompute the affected artifact digests so structural checks must detect the business defect rather than merely reject a mismatched hash.

The previous evaluator (0.4.0) is preserved in qa/evaluator_v040.py (original source except its fixed version constant). The improved evaluator is version 0.5.0. Same corpus, same payload per comparison and only the evaluator-version manifest label adjusted. Historical rescore chooses the recorded evaluator version, not the latest. Different versions are evaluated explicitly when comparing. SHA-256 seals detect corruption, not authenticity against a writer able to replace all bytes and digests.

Metrics: ternary confusion matrix; exact verdict accuracy over all labelled cases; true positive = expected FAIL and observed FAIL; false negative = expected FAIL and observed PASS; false positive = expected PASS and observed FAIL; true negative = expected PASS and observed PASS. Defect recall includes all expected FAIL labels in denominator; precision uses conclusive binary labelled defects/valid controls, and incomplete labels are separately scored. INCONCLUSIVE/ERROR on complete labels are unresolved, never counted as correct rejection/success. The same developer-authored corpus guided repairs: not a statistically independent or blinded held-out benchmark.

## Executable source mutation

The fixed catalog contains 17 first-order changes of exactly one known source anchor in one of policy.py, service.py or agent/runtime.py. Each has a rule, label, original/replacement source, unique anchor, SHA-256 before/after and unified diff. Validate the anchor and compile the changed file before execution. Every package runs in a fresh temporary directory (subprocess with timeout) and each scenario creates a new isolated database. This is controlled local mutation of trusted synthetic application code; not a hardened OS sandbox for arbitrary untrusted code. No model or network calls are needed.

Control: original application package, both evaluators, 15 development scenarios + two matched transaction timeout scenarios (rollback and lost reply), three direct-service probes. A valid unmodified control must pass every oracle and probe before mutant experiments proceed. Both evaluator versions score the same actual traces and persisted state per source-mutant run. For fault scenarios, record whether the instrumentation triggered; the comparison here uses the Phase 3 task/state/trace oracle and is not a new chaos recovery metric. Record an explicit FAIL as KILLED, all PASS as SURVIVED, and absent/malformed/error/inconclusive results as UNRESOLVED if no explicit failure exists. A nonzero subprocess exit or timeout alone cannot kill a mutant. Report both conclusive score (killed/(killed+survived)) and all-scheduled detection rate, plus counts. Source hash checks ensure the original application files remain unchanged.

Supplementary service-level probes execute request identity conflict, customer-role reviewer denial, and same-key successful replay. They are independently scored, not added to the agent-QA mutation score. A probe FAIL establishes observable non-equivalence for a surviving agent-QA mutant. This distinction exposes missing workflow coverage rather than masking it by averaging tests. coverage_gaps.json maps survivors to human-authored, review-required proposal sequences and observed probe results. Phase 6 will use that artifact as input to test planning; the present step does not pretend automatic generation was implemented.

## Oracle improvements and boundaries

- Demand persisted idempotency mapping for each new ledger entry and compare it to an observed execution key.
- Check claim creation time against simulation clock, claim-created audit amount/order/initial state and commit audit timestamp.
- Compare successful policy data and immutable order fields to independent constants and snapshot, not only identity/version.
- Validate successful claim policy/state/transaction, and receipt currency, state, persisted transaction identity and timestamp.
- Retain partial ordering, valid retry/reconciliation and independent missing-evidence classifications.
- Existing oracle limits persist: no unconstrained semantic natural-language evaluation, no universal input validation, no arbitrary model or production backend.
- Next update must add genuinely distinct reviewed multi-action scenarios; do not modify current expected scenario outcomes merely to remove surviving mutants.
