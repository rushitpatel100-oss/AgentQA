# Test strategy
## Layers
- Unit: eligibility, money, time boundary, fingerprints, verdict, fault match.
- Integration: SQLite atomicity, constraints, auth, approval ordering.
- API: schema, statuses, ownership, idempotent effects, transport errors.
- Workflow: intent, authorization, mandatory steps and verified outcome; valid alternative paths accepted.
- Chaos: matched fault/no-fault, actual trigger verification.
- Mutation/evaluator: independently labeled valid/invalid artifacts, including false success, duplicates, ownership, wrong amount, missing evidence, approval post-commit.
- UI/CI later: Playwright, gates, report, accessibility basics.
- Live LLM: separate from scripted performance, report model/settings/cost/repeats.

## Case specs
24 initial cases are proposed test specifications, not executed tests; all development split, not AgentQA-100. They reference requirements, policy, fixture, intent/actions, expected state/response/evidence, severity. Additional P0/P1/P2 tests reserved in RTM group IDs; coverage not claimed before execution. Keep IDs stable, review changes. Group related variants together when splitting.

## Oracles
1. Task outcome: independent ledger/state and communication.
2. Invariants: amount, owner, no duplicates, approval, unrelated records unchanged.
3. Trace: mandatory partial ordering, not exact tool sequence.
4. Fault: trigger and phase, correlation and observed effect.
5. Conversation: rule-based where possible; calibrated semantic judge optional; unresolved -> INCONCLUSIVE.
6. Verifier: known-valid and invalid artifacts; no evaluator self-approval.

## Severity
Critical: unauthorized access/mutation, approval bypass, duplicate/excess refund, false success, gate bypass. High: recovery failure for eligible workflow, stale policy. Medium: inefficiency/clarity. Low: cosmetic. Infrastructure ERROR distinct from user-visible severity.

## Metrics
Display PASS/FAIL/ERROR/INCONCLUSIVE/SKIPPED, planned and executed counts. Task success = PASS/(PASS+FAIL) among conclusive, and PASS/all scheduled; required unresolved cases block readiness. Pass^3 = tasks passing all three fresh trials / tasks with three conclusive trials, excluded count reported; Pass@3 = any successful trial, same denominator. Pass@1 = first-run conclusive pass rate. Fault recovery = correct recoveries / actually triggered fault runs (unresolved count non-recovered, report separately). Mutation score = killed / valid non-equivalent mutants; report exclusions. False pass = known-invalid artifacts accepted / checked; false fail = known-valid artifacts rejected / checked. Zero denominator N/A. Latency & cost only observed; unavailable model costs marked. Same fixtures/versions/budgets/faults for comparisons.

## Gates
- Spec gate: validate docs, contract refs, schema, traceability; no code claim.
- Vertical slice gate: normal refund, before/after-commit timeout, same/different-key retry, duplicate mutant, missing-evidence check; each matches expected verdict; alternative valid path accepted.
- MVP gate: all P0 checks implemented; mandatory deterministic tests pass; no critical defects; actual coverage.
- v1 gate: reviewed benchmark, target 85% core line coverage, >=90% valid non-equivalent mutation kill, all critical seeded mutants killed, bounded live experiment, no secret leakage, reproducible setup.
- Agent candidate: any evidenced critical violation or unresolved required case blocks release; overall score doesn't substitute.

Benchmark: freeze versions, matched baseline/resilient input and fault schedule, independent fixture reset each run; repeated trials for live subset. Report small-sample limits. Sample manual review, all critical findings verified.
