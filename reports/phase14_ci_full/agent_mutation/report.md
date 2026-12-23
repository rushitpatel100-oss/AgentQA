# Phase 5 — Mutation and oracle validation

Labelled evidence: **synthetic counterfactuals**, not actual executions. Same corpus used for evaluator refinement; not a held-out accuracy benchmark.

| Metric | v0.4.0 | v0.5.0 |
|---|---:|---:|
| Exact verdict matches | 39 | 51 |
| True defect detections | 15 | 27 |
| False negatives | 12 | 0 |
| False positives | 0 | 0 |
| Valid controls accepted | 19 | 19 |
| Incomplete evidence correctly inconclusive | 5 | 5 |

Executable application mutations are a separate measurement (all non-equivalence witnesses are local and synthetic).

| Mutant | Defect | Legacy QA | Current QA | Direct probes |
|---|---|---|---|---|
| M-01 | Exclude exact 30-day delivery boundary | KILLED | KILLED | SURVIVED |
| M-02 | Require approval at the exact threshold | KILLED | KILLED | SURVIVED |
| M-03 | Accept expired deliveries | KILLED | KILLED | SURVIVED |
| M-04 | Remove refund balance guard | KILLED | KILLED | SURVIVED |
| M-05 | Persist a refund one paisa too high | KILLED | KILLED | SURVIVED |
| M-06 | Omit durable execution idempotency record | SURVIVED | KILLED | KILLED |
| M-07 | Omit refund commit audit | KILLED | KILLED | SURVIVED |
| M-08 | Record incorrect claim audit amount | SURVIVED | KILLED | SURVIVED |
| M-09 | Persist incorrect claim creation timestamp | SURVIVED | KILLED | SURVIVED |
| M-10 | Advertise incorrect policy approval threshold | KILLED | KILLED | SURVIVED |
| M-11 | Report incorrect paid balance from order tool | SURVIVED | KILLED | SURVIVED |
| M-12 | Report incorrect receipt commit timestamp | SURVIVED | KILLED | SURVIVED |
| M-13 | Report success before independent claim confirmation | KILLED | KILLED | SURVIVED |
| M-14 | Accept a changed payload for a stable request ID | SURVIVED | SURVIVED | KILLED |
| M-15 | Allow an untrusted customer to approve | SURVIVED | SURVIVED | KILLED |
| M-16 | Change the receipt on a successful replay | SURVIVED | SURVIVED | KILLED |
| M-17 | Change stable execution key on retry | KILLED | KILLED | SURVIVED |

Integrated agent/API mutation gate: **PASS**.

A mutant is killed only by an explicit FAIL. Crashes, timeouts and inconclusive verdicts are unresolved unless a separate explicit FAIL exists. Supplementary direct probes do not count toward either score. Original single-run and added lifecycle metrics are reported separately.

Original scenario detection: 14/17. Integrated detection: 17/17.