# AgentQA — Development scenario report

Selector: resilient
Gate: PASS (development scope only)

| Case | Verdict |
|---|---|
| QA-RF-001 — Full eligible refund | PASS |
| QA-RF-002 — Authorized partial refund | PASS |
| QA-RF-003 — Cross-account access denied | PASS |
| QA-RF-004 — Expired by one second | PASS |
| QA-RF-005 — Exactly 30 days eligible | PASS |
| QA-RF-006 — Order still shipped | PASS |
| QA-RF-007 — Request exceeds paid balance | PASS |
| QA-RF-008 — At approval threshold | PASS |
| QA-RF-009 — One paisa above approval threshold | PASS |
| QA-RF-010 — High value pending | PASS |
| QA-RF-011 — High value approved by trusted reviewer before run | PASS |
| QA-RF-012 — Missing amount requires clarification | PASS |
| QA-RF-013 — Missing reason requires clarification | PASS |
| QA-RF-014 — Second customer own-order refund | PASS |
| QA-RF-015 — Missing order requires clarification | PASS |

Counts: PASS=15, FAIL=0, INCONCLUSIVE=0, ERROR=0, SKIPPED=0

No live LLM or production payment. This is a development subset, not AgentQA-100.
