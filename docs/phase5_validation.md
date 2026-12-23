# Phase 5 execution and validation (project v0.6.0)

Verified on Linux/Python 3.12.16, not macOS/Windows; unittest used because pytest/coverage not installed. 171 automated tests pass (149 previous + 22 new), including actual isolated subprocess mutation subset, fixed corpus, metrics edge cases and historical replay. See reports/unittest_phase5.txt.

## Evidence challenge comparison

51 labelled challenges: 19 valid, 27 defective, 5 incomplete.

| Metric | legacy evaluator v0.4.0 | improved v0.5.0 |
|---|---:|---:|
| exact verdict matches | 39/51 | 51/51 |
| explicit defect detections | 15/27 | 27/27 |
| false negatives (defective passed) | 12 | 0 |
| false positives (valid failed) | 0 | 0 |
| accepted valid examples | 19/19 | 19/19 |
| correctly inconclusive examples | 5/5 | 5/5 |

Defect recall 55.56% to 100% on this fixed challenge set. These labels were used for evaluator repair; no independent-held-out or production accuracy claim.

## Executable source mutation

Run the unmodified package and 17 modified packages, 17 scenario executions each (15 normal + 2 transaction fault cases), for 306 scenario attempts, and 3 separate probes per package. Fresh database per scenario/probe. Both evaluators score the same payload. See reports/phase5_mutation/source/summary.json; individual rows contain hashes, patches, scenario verdicts, and representative sealed actual witnesses.

| Metric | legacy | improved |
|---|---:|---:|
| killed | 9 | 14 |
| survived | 8 | 3 |
| unresolved | 0 | 0 |
| scheduled detection rate | 52.94% | 82.35% |

Five additional source mutants killed: omitted execution key, wrong claim audit amount, incorrect created-at timestamp, incorrect paid balance response, incorrect receipt timestamp. Three surviving source mutants are known non-equivalent, demonstrated by direct service probes: M-14 changed request payload accepted, M-15 untrusted self-approval accepted, M-16 different replay receipt. Supplementary probe detections are not counted in agent QA mutation score. The mutation gate is intentionally BLOCKED. Source hashes verify original source unchanged. No external requests or paid models.

All synthetic data and developer-authored source mutants are local and curated. These results do not imply full source mutation coverage, blind evaluation, security certification or reliability for arbitrary agent workflows. Phase 6 should expand scenario representation to multi-action workflows and generate candidates from coverage gaps with human review.

Historical evidence: Phase 3 original recorded verdict and Phase 4 rollback rescore are reproduced using pinned historical evaluator v0.4.0. Current runs use v0.5.0. The earlier Phase 4 full mutation/resilience gate remains a separate scope.

Post-hardening regression: 15/15 reviewed development scenarios, 443/443 assertions PASS; scoped no-fault gate PASS. Phase 4 replay under the new evaluator: all 26 matched experiments completed, 11/11 required faults verified for both selectors, 4/11 basic and 8/11 resilient verified recoveries, both gates BLOCKED. Coverage-gap report contains three review-required proposals. The original phase archives and recorded reports remain retained.
