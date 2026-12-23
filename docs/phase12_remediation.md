# Phase 12 remediation and verification

| Prior finding | Runtime/test correction | Independent verification |
|---|---|---|
| CH-POLICY-STALE | Reject version mismatch before claim creation; bounded read retry | Actual transformed wire response, observed rejection, fault occurrence and final ledger |
| CH-EXEC-WRONG-AMOUNT | Reject receipt inconsistent with positively verified existing settlement | Original fault commits exactly once, rejection matches corrupted receipt, normal reconciliation and final oracle pass |
| CH-EXEC-WRONG-TX | Same verified settlement reconciliation | Transaction identity checked against durable state |
| M-14 | Stable request identity conflict across separate agent runs | Confirm 409 / REQUEST_ID_CONFLICT and unchanged state |
| M-15 | Customer approval attempt after real pending agent result | Direct HTTP from trusted harness must return 403 / FORBIDDEN and leave snapshots unchanged |
| M-16 | Same execution key replay after real agent commit | Exact original receipt, one ledger entry and unchanged state |

The original single-run mutation metric (14/17) and independently reviewed combined workflow matrix (17/17) remain visible. The added three lifecycle scenarios extend the integrated mutation scope to 17/17. All 10 frozen inputs remain unchanged. The independent QA evaluator still rejects accepted inconsistent tool data. Explicit semantic rejection is checked against recorded injected responses and state. The local witness returns only a boolean; it is a simulator mechanism, not evidence of concurrency-safe settlement verification in production.

All 241 automated tests and seven standalone investigation checks passed. Full release passed with six verified recoveries and zero current findings. Separate full mock model benchmark correctly blocked on the deliberately inconsistent test double. The prior Phase 10 Qwen real-model result (user-provided terminal output, 62/62 Qwen trials, 54 model-exercised trials, 218 calls) is not independently replayed here and the user's Mac evidence is not bundled. Phase 12 does not measure actual inference or certify production readiness.
