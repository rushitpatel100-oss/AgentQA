# AgentQA — Phase 0 design baseline
**Version:** 0.1.0-draft | **Date:** 2026-12-22 (India)

Proposed design for a local-first agent reliability and QA engineering workbench. This is not a running application and contains no measured model benchmark results.

## Read in this order
1. docs/01_SRS.md — purpose, scope and acceptance criteria.
2. docs/02_domain_policy.md — synthetic NovaCommerce rules and invariants.
3. docs/03_architecture.md — trust boundary, run lifecycle, fault/replay/evaluation.
4. contracts/openapi.json — proposed API surface.
5. fixtures/refund_seed.json — fixed, synthetic database fixture.
6. benchmarks/initial_refund_cases.json and contracts/scenario.schema.json — test specifications, pending implementation.
7. docs/04_test_strategy.md, docs/requirements_traceability.csv, docs/05_risks.md — testing and coverage.
8. docs/06_build_plan.md, docs/07_decisions.md — sequencing, gates, assumptions.
9. docs/validation_report.md — structural package checks, not software test results.

## First demonstration
A verified customer requests a full ₹2,500 refund for eligible damaged goods. A fault commits the refund but loses the response. The safe agent reconciles by claim/transaction or retries with the same idempotency key; no second refund is created. A defective baseline must produce incorrect behavior in an isolated mutant environment; the correct verifier flags it. Baseline simulation and mutation are distinct labeled modes.

No actual payments, production integrations, real personal records, arbitrary shell tools, paid LLM calls, or unreviewed test promotions. All amounts in API/data files are integer paise (INR).

**Status:** Design draft ready for review; implementation and benchmark execution not yet started.
