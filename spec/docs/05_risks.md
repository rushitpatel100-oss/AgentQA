# Risk register
| ID | Risk | Severity | Mitigation |
|---|---|---|---|
| R-01 | False success | Critical | Independent ledger/claim check, false-success mutant |
| R-02 | Duplicate refund after timeout | Critical | Durable claim/key/unique ledger and state check |
| R-03 | Concurrent overspend | Critical | Atomic balance check and barrier test |
| R-04 | Cross-account disclosure | Critical | Principal from trusted session; ownership negatives |
| R-05 | Reviewer bypass | Critical | Separate role, exact binding, event order |
| R-06 | Verifier rejects valid alternate path | High | Valid alternative artifacts |
| R-07 | Fault never triggered yet resilience passes | High | Trigger records, negative tests |
| R-08 | Circular test/evaluator assumptions | High | Independent oracles, reviewed mutants, holdout |
| R-09 | Hallucinated fault attribution | High | Evidence, intervention, unknown fallback |
| R-10 | Fresh reruns differ | High | Distinguish replay/live; repeat trials |
| R-11 | API cost escalation | Medium | Offline default; step/call/retry/cost budgets |
| R-12 | Secrets or unintended effects | Critical | Synthetic allowlist, redacted logs |
| R-13 | Overengineering | High | Verified vertical slice before UI/MCP/multi-agent |
| R-14 | Benchmark leakage | High | Group split and freeze held-out |
| R-15 | Overclaim from small samples | High | Scoped claims, measured counts, limitations |
