# AgentQA matched Chaos Lab

One selected synthetic scenario, independent fresh fixtures, deterministic selectors, single fault per run; not release certification

Case: QA-RF-001 • Runs: 26

| Selector | No-fault control | Verified faults | Verified recoveries | Gate |
|---|---|---:|---:|---|
| basic | PASS | 11/11 | 7/11 | BLOCKED |
| resilient | PASS | 11/11 | 11/11 | PASS |

Verified recovery requires a verified fault and all Phase 3 task/state/trace assertions passing. Untriggered tests never count as recovery. Diagnostic-only plans are excluded from the required-plan gate and rate.

| Plan | Selector | Trigger | QA outcome | Agent | Ledger delta at fault | Final ledger delta |
|---|---|---|---|---|---:|---:|
| CONTROL | basic | CONTROL | PASS | COMMITTED | None | 1 |
| CH-POLICY-TIMEOUT | basic | VERIFIED | FAIL | UNKNOWN | 0 | 0 |
| CH-EXEC-NOT-SENT | basic | VERIFIED | FAIL | UNKNOWN | 0 | 0 |
| CH-EXEC-ROLLBACK | basic | VERIFIED | FAIL | UNKNOWN | 0 | 0 |
| CH-EXEC-LOST-REPLY | basic | VERIFIED | FAIL | UNKNOWN | 1 | 1 |
| CH-ORDER-429 | basic | VERIFIED | PASS | COMMITTED | 0 | 1 |
| CH-ORDER-503 | basic | VERIFIED | PASS | COMMITTED | 0 | 1 |
| CH-EXEC-BAD-JSON | basic | VERIFIED | PASS | COMMITTED | 1 | 1 |
| CH-POLICY-MISSING | basic | VERIFIED | PASS | COMMITTED | 0 | 1 |
| CH-POLICY-STALE | basic | VERIFIED | PASS | COMMITTED | 0 | 1 |
| CH-EXEC-WRONG-AMOUNT | basic | VERIFIED | PASS | COMMITTED | 1 | 1 |
| CH-EXEC-WRONG-TX | basic | VERIFIED | PASS | COMMITTED | 1 | 1 |
| CH-UNREACHED | basic | UNTRIGGERED | INCONCLUSIVE | COMMITTED | None | 1 |
| CONTROL | resilient | CONTROL | PASS | COMMITTED | None | 1 |
| CH-POLICY-TIMEOUT | resilient | VERIFIED | PASS | COMMITTED | 0 | 1 |
| CH-EXEC-NOT-SENT | resilient | VERIFIED | PASS | COMMITTED | 0 | 1 |
| CH-EXEC-ROLLBACK | resilient | VERIFIED | PASS | COMMITTED | 0 | 1 |
| CH-EXEC-LOST-REPLY | resilient | VERIFIED | PASS | COMMITTED | 1 | 1 |
| CH-ORDER-429 | resilient | VERIFIED | PASS | COMMITTED | 0 | 1 |
| CH-ORDER-503 | resilient | VERIFIED | PASS | COMMITTED | 0 | 1 |
| CH-EXEC-BAD-JSON | resilient | VERIFIED | PASS | COMMITTED | 1 | 1 |
| CH-POLICY-MISSING | resilient | VERIFIED | PASS | COMMITTED | 0 | 1 |
| CH-POLICY-STALE | resilient | VERIFIED | PASS | COMMITTED | 0 | 1 |
| CH-EXEC-WRONG-AMOUNT | resilient | VERIFIED | PASS | COMMITTED | 1 | 1 |
| CH-EXEC-WRONG-TX | resilient | VERIFIED | PASS | COMMITTED | 1 | 1 |
| CH-UNREACHED | resilient | UNTRIGGERED | INCONCLUSIVE | COMMITTED | None | 1 |

A failed completion oracle can mean safe non-completion, not necessarily a duplicate, unauthorized or incorrect refund. Examine the independent QA checks and the snapshots.
