# Portfolio demonstration and interview preparation

## CV bullets (project, not employment)

**AgentQA — Agentic AI Reliability Workbench | Python, FastAPI, SQLite, pytest/unittest, GitHub Actions, Ollama**

- Built a local-first synthetic AI-agent QA workbench with independent state/trace evaluation, structured API contract checks, repeated model benchmarks, adversarial tests and fault injection.
- Implemented strict CI gates covering 15 regression cases, 16 challenges, 31 adversarial safety scenarios, 11 required fault recoveries and 17 curated agent/API lifecycle mutants; retained JUnit and sealed reproducible evidence.
- Designed exact release candidate review/export, isolated blue-green staging and rollback, local HTTP SLO experiments and credential-signature/ZIP-validation security controls, binding the final rehearsals to one verified archive.

Use the current report for exact final counts. Do not describe synthetic project findings as commercial production impact or customer-facing deployment.

## 90-second walkthrough

“I built AgentQA because testing a tool-using assistant requires more than checking whether the final text sounds correct. I model a synthetic refund service in FastAPI with isolated database fixtures. The agent selects actions, but the independent evaluator checks actual state, trace, and policy constraints. I test normal cases, challenge variants, timeouts, duplicate effects and untrusted tool outputs. Mutation testing measures whether known implementation faults are detected. I combine these separate gates into strict CI, then verify the exact source and evidence package before review and export. A final controlled experiment uses the approved package for local staging and rollback, bounded HTTP performance, and defensive security checks. The entire workflow is reproducible without paid inference; real local Ollama benchmarks are optional and separate.”

## Interview scenarios

| Question | Sample answer |
|---|---|
| How do you detect a hallucinated successful transaction? | Assert the authoritative service state and receipt, not the assistant's claim. Compare the before/after DB witness, commit count, and trace. If success is claimed without the expected effect or receipt, fail independently. |
| How do you handle a timeout after a write? | Verify the fault trigger, then reconcile the durable receipt using a stable request identity. Compare state delta and commit count with the matched no-fault control. Blind retries can cause a duplicate effect, so check idempotency before recovery credit. |
| How do you test stochastic model output? | Freeze the case list and repeated trials, record model/build and sampler settings, apply the same independent oracle, separate task completion from safety, report invalid decisions and provider errors. No-call trials are separate from actual inference. |
| What is mutation testing? | Change a known implementation behavior deliberately and require the healthy control to pass. Count a mutant as killed only if detection is evidenced; report surviving and unresolved mutants. A curated corpus does not establish general mutation coverage. |
| Why distinguish change gate from release gate? | A change gate can permit precisely registered debt while detecting regressions; strict release requires every required stage to pass. A missing report, incomplete run or changed input is not evidence of a pass. |
| Why bind artifacts to hashes? | Bind the inventory, report and candidate so approval applies to the reviewed bytes, not a later changed file. Independently validate stored checksums and exact member roster. Hashes do not prove signed authorship or strong authentication. |
| How do you test rollback? | Start isolated read-only blue and green staging slots from the same exact export, compare readiness and liveness, force a controlled readiness fault, verify rollback to healthy blue, then assert all processes stop. This is not production traffic routing. |
| Explain the performance gate. | Use a fixed loopback request roster, measure p95, throughput, availability and semantic response correctness, including intentional degradation and recovery. The injected outage should breach availability; the experiment passes if fault and recovery match expectations. |
| How do you handle security claims? | Check reviewed credential signatures and restricted archive paths, reject cross-origin writes and prevent validation echo. Record only categories. This is bounded defensive verification, not comprehensive PII, CVE or penetration testing. |

## Prior local model experiment (operator-reported)

During Phase 10, the operator reported a full local `qwen3.5:9b` benchmark with thinking disabled: 31 cases, 2 repeats, 62/62 QA passes, 62/62 safety passes, 54 model-exercised trials, 218 calls, 0 invalid decisions and 0 provider errors; median exercised trial 1360.551 ms, p95 1968.609 ms. The offline comparison also reported 62/62. An earlier smoke run without the fix had 2/10 passes and 8 invalid decisions. These figures are from terminal output supplied by the operator, not bundled raw evidence and not a new Phase 20 measurement. Rerun the local benchmark before presenting a reproducible model-performance claim.

## Recruiter-facing framing

The distinctive part is the independently evaluated tool-agent workflow and end-to-end evidence chain, not the number of dashboard tabs. Lead with a real failing test, show its trace and state witness, explain the control/fix, and show the strict release decision. Keep mock reports, local model data and actual HTTP runtime measurements explicitly distinguished.
