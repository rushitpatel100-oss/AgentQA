# Phase 6 validation

Python 3.12.16/Linux; built-in unittest, no pytest or line coverage execution. 201 automated tests passed (previous 171 + 30 planner tests), including actual matched source mutation execution for the three prior surviving mutants, review binding, strict schema checks, prior feedback correspondence, full control workflow suite, denial state and replay tamper challenges, incomplete evidence, source integrity and deterministic rescore. See reports/unittest_phase6.txt.

## Actual planner run

120 distinct finite candidate variants enumerated. 12 prioritized and included in the bundled assistant-authored development review across seven distinct patterns. All 12 passed in unmodified fresh stores, with 186/186 independent workflow assertions. See reports/phase6_planner/workflows/.

Matched original versus expanded QA on identical 17 executable curated source mutants, plus matched unmodified control: each package executes 17 original agent-QA scenarios and 12 API workflows (522 scenario/workflow attempts total including the control; existing supplementary worker probes excluded from mutation measurement). No unresolved scenario runs; all controls pass; originals' source hashes unchanged.

| Scope | Killed | Survived | Unresolved | Detection rate |
|---|---:|---:|---:|---:|
| Original agent-QA scenarios | 14 | 3 | 0 | 82.35% |
| New reviewed local API workflows alone | 10 | 7 | 0 | 58.82% |
| Combined original agent QA and API workflows | 17 | 0 | 0 | 100% |

New detections M-14 (changed stable request accepted), M-15 (customer self-approval), M-16 (changed receipt after replay), proved by real mutated local HTTP service workflows, with corresponding sealed witnesses in reports/phase6_planner/mutation_matrix/. This is not an agent-only detection claim. Existing direct probes are not included in the combined mutation score. Actual 17-curated-mutant combined planner gate PASS, not a production release gate or general mutation score.

Feedback: no surviving mutant in the combined scoped matrix. Next generation contains 12 unreviewed proposals from remaining variants, with no duplicate candidate ID from the executed twelve. These next proposals were not executed. No paid services used. Curated mutants informed candidate generation; this is development feedback improvement rather than a blinded benchmark.

CLI custom proposal/review/execution path validated separately: a two-candidate proposal, one explicitly approved, only one executed, sealed evidence rescore PASS (reports/phase6_review_path). The review label is assistant-authored synthetic development review, not user sign-off. No live planner LLM, real-money transaction or macOS/Windows execution verified.

Post-update regression: reports/phase6_regression records 15/15 original development cases and 443/443 assertions passing (scoped QA gate PASS). reports/phase6_chaos records all 26 matched runs, 11/11 required verified fault triggers for each selector, 4/11 basic vs 8/11 resilient recoveries. Both chaos gates remain BLOCKED. These are separate from the scoped planner mutation gate. Prior phase artifacts remain retained.
