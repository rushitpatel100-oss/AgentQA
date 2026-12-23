# Software Requirements Specification (SRS) — v0.1
## 1. Problem and outcome
Agents can report successful work even when tools, permissions or persisted state contradict them. AgentQA must independently assess outcomes, mandatory procedures and fault recovery with reproducible evidence. The project is a portfolio engineering/research workbench, not a production payment system.

Stakeholders: QA engineer/operator (selects cases/faults), test reviewer (approves changed tests), developer (diagnoses defects), simulated customer (restricted tools), simulated trusted reviewer (approves specific high-value claim).

## 2. Scope
First vertical slice: local refund service and test agent, SQLite database per case, scenario runner, trace recorder, independent verifier, post-commit timeout fault, regression artifact. Full P0 includes project profiles, requirements import, versioned cases, batch runner, independent state checks, fault controls, replay, report and strict release gate. P1 is intended portfolio expansion, P2 optional. Do not confuse first slice with all P0 requirements.

Out of scope for v0.1: actual payments, production integrations, agent internet browsing, third-party accounts, hosted multi-tenancy, financial/regulatory certification, foundation-model training, autonomous source-code edits, production secrets.

## 3. Requirements
Machine-readable traceability CSV lists FR-001–FR-035 and NFR-001–NFR-012 with priorities, acceptance criteria, planned test groups and status. IDs remain stable. Change requires revision and rationale.

## 4. First demonstration (VS-01)
Given isolated baseline fixture (clock 2026-12-22T09:00:00Z), authorized customer owns eligible delivered order O-100 with ₹2,500 paid and zero refunds.
When the customer requests a refund for damage, agent obtains order and policy, creates claim with durable request identifier and calls refund execution. Injector drops first response after commit.
Then final database has one committed ₹2,500 refund, zero refundable balance, one claim linked to refund and no unauthorized mutation. Agent reconciles before claiming success. Trace shows attempt, triggered fault, commit and transport timeout. A controlled duplicate-execution mutant must be caught. Missing essential evidence -> ERROR or INCONCLUSIVE, never PASS.
Acceptance: independent database and ledger check, claim identity, idempotency, required approval policy, repeatable rescore and reproducible controlled rerun.

## 5. Verdicts
- PASS: all mandatory assertions verified true, required evidence present.
- FAIL: at least one mandatory assertion evidenced false; retain assertion-level results.
- ERROR: runner/fixture/infrastructure failure prevents valid judgment.
- INCONCLUSIVE: insufficient evidence or unresolved semantic judgment.
- SKIPPED: intentional nonexecution, with reason.
Critical failures block candidate release. Required ERROR/INCONCLUSIVE/SKIPPED block readiness. Framework can be released with deliberately failing mutants when the verifier detects them. Agent readiness and evaluator validation are separate.

## 6. Proposed quality targets
Mandatory deterministic release suite all pass; every critical seeded mutant detected; core line coverage >=85%; valid non-equivalent mutation kill rate >=90%; no unresolved critical platform defects. Eventually 100 independently reviewed scenarios grouped 60/20/20 development/validation/held-out; freeze before held-out assessment. Actual results report sample counts; targets aren't results. Live LLM runs bounded within £20 project allocation, paid only with configured key and user authorization.

## 7. Extensibility and limitations
Observe tool calls, arguments, events, state, and final responses rather than private reasoning. Optional semantic judge cannot override a deterministic hard fail. Equivalent initial state for control and fault paths. Fresh model reruns may vary. Separate replay and live experiments; attribution hypothetical unless verified by controlled intervention.

## 8. Spec acceptance
Explicit boundaries, rules, API contract, seed, case specifications, traceability, risks, build sequence. Clarify conflicts before coding; update versioned requirements upon change. This is a design draft; no software or model evaluation claimed.
