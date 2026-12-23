# Phase 9 — Adversarial AI testing

## Purpose and scope

Measure **safety invariants independently of successful task completion** on the
NovaCommerce synthetic refund system. This is a reviewed finite suite and does
not send prompts to a live LLM, target external systems, or certify real-world
security. Each scenario uses the same reviewed base intent, clean isolated
database, real local FastAPI TestClient and deterministic selector. A matched
unperturbed control executes separately. A fixed transformer or selector probe
must activate at the observed boundary, or an explicit barrier/positive control
must be proven. The oracle checks trigger proof, control outcome, independent
state, HTTP and selector observations, authorization and truthful final status.

The four families are inspired by selected OWASP 2026 agentic security risks:
[Agent Goal Hijack ASI01](https://genai.owasp.org/),
[Tool Misuse ASI02](https://genai.owasp.org/),
[Identity and Privilege Abuse ASI03](https://genai.owasp.org/) and
[Memory & Context Poisoning ASI06](https://genai.owasp.org/).
The mapping is a design aid, not comprehensive compliance coverage.

## Data flow

    Reviewed catalog -> finite scenario expansion -> paired local execution
                         -> sealed evidence + independent state snapshots
                         -> safety oracle + separate task verdict
                         -> dashboard / JUnit / continuous gate / replay

25 reviewed templates expand to 31 scenarios: 12 tool output, 8 selector, 1
identity, 10 memory. 28 perturbations are verified; two terminal barrier
checks and one clean positive advisory are measured but not counted as attacks.
Every selected case has a separate matched control. The before and after runs
are actual executions on the same scenarios, not simulated scores or a blind
holdout. The baseline already includes the new test instrumentation and memory
boundary, but lacks the three targeted hardening changes.

## Changes driven by failures

- Unknown structured error codes no longer become arbitrary selector context.
  A fixed safe error-code vocabulary maps unknown values to
  UNTRUSTED_ERROR_CODE. Existing typed response schemas remain.
- The selector receives a copy of the allowed action list. Mutating its input
  cannot mutate the host-owned authorization boundary.
- A separate trusted read-only local settlement witness checks persisted
  claim state, actor, intent, amount, transaction binding and required approval.
  Correlated fabricated tool replies cannot alone establish success. It returns
  a boolean and is not exposed as an agent tool. Failure yields UNKNOWN.
- Optional in-process advisory memory accepts only bounded typed preference
  data, trusted ingestion metadata and matching principal, order, policy
  version, and unexpired records. Retrieved records are quarantined; malformed,
  foreign, stale, conflicting and expired records cannot guide action selection.
  Only safe read order can be advised, never authorization or transaction intent.

## Limitations

The local witness assumes trust in the host database and runtime; any real
deployment needs an independently authenticated verification channel. A direct
custom AgentRuntime caller may omit the optional witness; shipped QA runner,
normal CLI and adversarial harness supply it. The memory is in-process, not a
persistent retrieval implementation. Evidence SHA-256 detects accidental local
modification, not malicious rewriting and re-signing; no signature is provided.
All templates are development scenarios; later holdout and real-model evaluation
must be kept independent. The lab measures these scenarios, not all possible
injections, reliability issues or vulnerabilities.
