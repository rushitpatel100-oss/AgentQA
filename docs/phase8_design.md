# Phase 8 — Continuous QA architecture

## What makes this an agentic reliability portfolio project

Rather than only assert chatbot text, this pipeline launches the existing offline agent and
backend in fresh fixtures, verifies sealed execution evidence against independent persistent
state, measures whether deliberately injected faults were triggered, runs real source mutants,
and verifies approved workflow coverage. It can identify a changed failure even if the aggregate
count is unchanged. This is a deterministic QA orchestration pipeline, not a generative model.

## Profiles and gates

| Stage | Quick | Full |
|---|---|---|
| Frozen scope policy | yes | yes |
| Unit/integration test suite | yes | yes |
| 15 original regression scenarios, evidence replay | yes | yes |
| 16 challenge cases, eight paired relationships | yes | yes |
| 26 matched fault / control runs | no | yes |
| 51 oracle challenges, 17 original executable source mutants | no | yes |
| 12 approved workflow controls, 17 combined source mutants | no | yes |

The change gate checks required stage completeness, exact evidence validity and new blockers.
Known debt can only match a frozen signature from measured Phase 5/6 evidence:
three verified resilient fault recovery failures (fault trigger, outcome, agent code,
ledger delta and exact nonpassing assertion IDs); three surviving agent-only mutants tied
to the frozen catalog. An unverified fault, changed signature, unknown survivor, unresolved
individual run, missing roster or infrastructure error is new blocking evidence. The debt
list is not automatically refreshed. It is not authentication, risk acceptance by the user
or a production waiver. The strict release gate requires all full stages and no findings; the
basic selector is a comparator, not the intended release candidate. A quick run marks
release NOT_EVALUATED. Original-agent mutation coverage remains a separate, stricter
requirement even though combined agent/API workflows detect all curated mutants.

## Challenge-set rationale

The challenge suite and relation roster were authored from the published synthetic policy
before executing Phase 8. A case signature excludes request ID and presentation fields,
and includes fixture, actor, setup and intent. The loader rejects duplicate inputs from the
original case suite or challenge set. All cases are required. A metamorphic pair shares
controlled conditions and checks an expected relationship after the change; it uses actual
ledger deltas, agent decisions, claim deltas and unchanged prior rows. Both case evidence
envelopes are independently re-read/rescored; missing or non-conclusive evidence prevents
relation PASS. Challenge data is frozen in `agentqa/data/ci_challenges.json` and
`ci_relations.json`. It is a same-fixture, test-author-known challenge set, not a blind
holdout corpus or a statistically representative sample. The same independent evaluator
is reused; the separate cross-case relation check reduces dependence on one case verdict.

## Artifact contract

New run directory; no overwrite. `manifest.json` records runner version, Python version,
timestamps, SHA-256 source-tree manifest and frozen CI policy SHA. An available GitHub
commit SHA is recorded as context. Separate artifacts for original regression, challenge,
resilience, agent mutation and combined mutation are written by their original engines.
Stage results and defect records refer to report-owned paths; exact fingerprints derive
from structured, stable failure signatures (not volatile timestamps or run IDs). Report
generation emits machine-readable summary, individual defect records and human-readable
markdown, plus stage-level JUnit. Underlying scenario suites retain their own JUnit results.
Source changes during a pipeline run block the scope gate. Error stages cannot pass
or be classified as known debt. A failed strict release gate returns a nonzero exit
code while preserving the completed report.

The dashboard surfaces bundled and completed local CI runs. The CI page shows the two
gates separately, stage metrics and defect classifications. Individual challenge evidence
is verified on read. Relations and aggregate stages show their actual records; when no
sealed evidence exists, the inspector says so. The SHA envelope covers local evidence
only, not every report aggregate or digital authenticity. CLI runs are intentionally not
launched by a dashboard API, to avoid recursive subprocess unit-suite runs and unbounded
shell access. No deployment, real transactions or external targets.

## GitHub workflow

- Full change gate on push and PR; full strict gate on Mondays and when manually selected.
- Never use pull_request_target; read-only contents; no secrets, deployment credentials,
  agent API keys or arbitrary user commands. SHA-pinned actions are checked against their
  public releases; package installation needs network access. Dependencies are directly pinned,
  not fully transitive locked.
- A failing command fails the job; summary publication and artifact upload are always attempted.
  A killed runner or installation failure may not produce all artifacts. Artifacts expire in
  14 days. Actual remote GitHub execution is not verified in this local build.

## Next phase

Design an adversarial and memory/context testing extension with untrusted data boundaries and
optional separate local-LLM runs. Improve the three measured resilience gaps under fresh fault
variants, then expand the benchmark toward 100 genuinely diverse reviewed scenarios.
