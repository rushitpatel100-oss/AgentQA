# Decision log (draft)
| ID | Decision | Rationale / status |
|---|---|---|
| ADR-01 | Working name AgentQA; fictional NovaCommerce | User endorsed starting concept; name not trademark-checked |
| ADR-02 | Local-first SQLite + Python + pytest | Low cost, inspectable; transactions and isolated DBs |
| ADR-03 | Deterministic core, optional judge | Objective assertions independent of LLM |
| ADR-04 | Refunds first | Strong stateful failure demo |
| ADR-05 | 30 days, approval >₹5,000, integer paise | Chosen fictional rules, not law |
| ADR-06 | Stable request/claim IDs, keyed replay and database uniqueness | Separate intent, idempotency, business invariant |
| ADR-07 | Trusted reviewer actor | No agent self-authorization |
| ADR-08 | Offline scripted baseline plus model adapter | Prior £20 budget; paid optional, live results separate |
| ADR-09 | 24 initial specs; 100 reviewed cases for v1 | Do not call planned cases executed |
| ADR-10 | Vertical slice, P0 MVP, P1 release, P2 optional | Avoid broad unfinished demo |
| ADR-11 | Recorded snapshots, rerun, intervention separate | Honest reproducibility boundaries |
| ADR-12 | Review generated case before promotion | Avoid weakened assertions/circular scoring |
| ADR-13 | Strict ERROR/INCONCLUSIVE gate | Avoid false PASS |
| ADR-14 | Proposed API/fixture v0.1 | Contract tests and review before freeze |
