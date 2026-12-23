# Phase 6 — Bounded closed-loop QA planning (project v0.7.0)

## Architecture

Structured mutation feedback + independently reviewed fixture and QA case coverage -> finite proposal generator -> risk and diversity ranker -> strict plan validation -> exact proposal review -> trusted finite HTTP action compiler -> fresh synthetic service and database per workflow -> independent shadow-state oracle -> sealed evidence -> matched real source-mutant experiment -> next structured feedback -> new unreviewed proposals.

The planner is a deterministic offline decision agent with feedback-driven candidate selection, not a generative LLM. Pattern families, policy risk priors, risk weights and available fixture are reviewed developer choices. It autonomously enumerates parameter combinations and ranks candidates rather than allowing a model to generate executable code or determine pass criteria. It consumes only structured mutant status and previously executed proposal IDs; report narrative has no authority. The bundled feedback is a condensed, measured Phase 5 source-mutation report; matching test checks correspondence to archived report. The active planner computes new proposals, not a list of stored outcomes.

## Proposal and review

Strict Pydantic models accept only known patterns, fixture order ID, amount in integer paise and supported reason; semantic ID is derived from those fields. Independently validate eligibility and amount partition using fixture clock, ownership and approval threshold. Candidate rule link and targeted surviving mutants must match the approved pattern mapping. No candidate-supplied code, absolute URL, shell, arbitrary tool, credential, expected result or database write. Rank score = fixed pattern severity + 35 if linked to an observed surviving mutant + 2 per missing reference up to five from previously reviewed single-intent cases. This is a heuristic, not a probabilistic risk estimate. Prioritize one per available pattern, then favor new pattern/order combinations and penalize repeating patterns to diversify. Fixed 1–30 proposal budget; finite candidate enumeration from order boundaries, smallest amounts, half paid, threshold+1 and selected reasons; exclude executed candidate IDs on replanning.

Plan contains normalized feedback, fixture and case-set hashes, previously executed IDs, surviving IDs, candidate count and typed ranked proposals. A local review binds exact whole-plan digest and each approved candidate digest. Reviewer is a label and not external identity or digital signature. The default demo's bundled review is assistant-authored for these exact development cases, not a claim of user sign-off. Custom workflows require separate explicit ID approvals. Editing a plan, fixture, case set or reviewed candidate invalidates its binding. Hashes detect local inconsistency, not malicious rewrites of both plan and review.

## Finite trusted workflow grammar

| Pattern | Rule | Expected workflow |
|---|---|---|
| request_conflict | BR-05 | Create a claim, replay the identical request, attempt changed amount on same request, expect 409 REQUEST_ID_CONFLICT and no mutation, read original claim. |
| customer_approval | BR-10 | Create high-value pending claim; customer attempts approve (403), read remains pending; execute pending claim (409). |
| same_key_replay | BR-08 | Create eligible claim, execute key K1, replay K1 (identical receipt/unchanged state), replay key K2 (same receipt/new key binding only), confirm. |
| cross_account | BR-02 | Create own claim; other customer read and execute (404 generic message, no side effects); owner reads original. |
| balance_recheck | BR-04 | Create distinct requests each affordable alone but together over paid, commit first, deny second (409 INSUFFICIENT_BALANCE), confirm second claim remains READY. |
| key_conflict | BR-08 | Create distinct eligible claims, execute first K1, attempt execute other with K1 (409 IDEMPOTENCY_CONFLICT), confirm other remains READY. |
| reviewer_flow | BR-06 | Create high-value pending; execution denied until trusted reviewer approves; then execute and confirm. |

All endpoint methods/paths, actor assignments, request IDs, keys and parameters are compiled into known local TestClient calls. Distinct claims have distinct reasons/request IDs. API negative authorization tests are issued by the trusted QA harness on the synthetic local platform only, not exposing reviewer tools to the consumer agent. Each workflow gets a fresh temporary SQLite store; at most six calls.

## Independent oracle and evidence

The expected shadow state starts from reviewed seed, not the running service's outputs. Only opaque claim and transaction IDs are bound from successful responses, validated and compared to independent database effects. For each step compare actual request to compiled request, HTTP status to independent expectations, exact structured response (or the expected error shape/code and generic non-leaking 404 message) to shadow state, and all persisted tables to independently modelled state. Simulate expected claims, approvals, ledger, key mappings and audit rows with fixed clock. Snapshots are chained; failures report explicit mismatches. Missing/truncated evidence, unexpected 5xx and inconsistent provenance are INCONCLUSIVE, not automatically successful mutant detections. No synthetic auth token in normal trace. Sealed evidence includes oracle version, fixture/candidate digest, plan and review hash, initial snapshot and per-step request/status/body/before/after. Replay does not call backend.

## Matched benchmark and feedback

Unmodified control must pass old 17 agent-QA scenarios and all 12 new API workflows. Each of the same 17 Phase 5 reviewed mutants runs in an isolated copied package with fresh databases. Use existing evaluator v0.5.0 for original suite; workflow oracle v1.0 for new suite. Mutation score for the expanded suite combines explicit FAIL in either suite, not supplementary direct probes. Errors/inconclusive only without any explicit FAIL are UNRESOLVED; unresolved individual executions also block the scoped planner gate. Capture representative workflow evidence for each failing pattern. Verify original application source hashes unchanged. Derive new structured feedback from actual combined results and reviewed control-pass candidate IDs, regenerate proposals excluding those IDs, and store them as unreviewed. No execution of second generation.

Limitations: one synthetic app, fixed fixture, finite patterns, curated known mutants used to guide tests, not independent holdout; no free-form test generation, live LLM, production network or arbitrary target testing, no real transaction. The UI stage will surface distinct gates for original QA, chaos resilience, mutation challenge and combined planner closure.
