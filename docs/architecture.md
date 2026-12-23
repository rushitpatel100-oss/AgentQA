# AgentQA architecture

## System and evidence boundary

```mermaid
flowchart LR
    U[Reviewed synthetic cases] --> A[Agent runtime]
    A --> P[Selector: offline or optional Ollama]
    P --> A
    A --> T[Allowlisted business tools]
    T --> S[FastAPI synthetic refund service]
    S --> D[(Isolated SQLite fixture)]
    A --> E[Trace and state witnesses]
    D --> E
    E --> J[Independent evaluator]
    J --> C[Continuous QA: eight required stages]
    C --> R[Verified source/evidence candidate]
    R --> X[Human or simulated local review and exact export]
    X --> B[Read-only staging and rollback]
    X --> L[Bounded loopback performance]
    X --> H[Defensive security checks]
    B --> I[Same-candidate integration evidence]
    L --> I
    H --> I
    I --> V[Local dashboard]
```

## Components

| Layer | Code | Responsibility |
|---|---|---|
| Synthetic API | `agentqa/api.py`, `service.py`, `db.py`, `policy.py` | Refund rules, state, idempotency and API validation |
| Agent | `agentqa/agent` | Tool execution, typed action selection, memory and durable receipt reconciliation |
| Independent QA | `agentqa/qa` | Test catalogue, isolated runs, state/trace witnesses, deterministic evaluation and evidence sealing |
| Resilience | `agentqa/chaos` | Fault plans, trigger verification and matched controls |
| Mutation and planning | `agentqa/mutation`, `planner` | Curated real source mutations, oracle challenges, bounded proposals, reviewed workflow coverage |
| Continuous QA | `agentqa/continuous` | Frozen scope, stage execution, separate change/strict gates, JUnit and JSON artifacts |
| Model benchmark | `agentqa/modelbench` | Repeated action-selection trials, local model provenance, mock vs Ollama separation |
| Triage/learning | `agentqa/dashboard/triage.py`, `agentqa/learning` | Evidence-based hypotheses, review-only regression retention |
| Release | `agentqa/release` | Inventory, checksums, strict gate revalidation, candidate, approval and export |
| Rehearsals | `agentqa/deployment`, `performance`, `security` | Local staging, rollback, performance SLO arithmetic, defensive controls |
| Integration | `agentqa/portfolio`, `portfolio_demo.py` | Recompute combined decision and reject mismatched archive/candidate/approval identities |
| Dashboard | `agentqa/dashboard/static`, `dashboard/app.py` | Loopback-only FastAPI service; vanilla JS render functions, evidence views |

## Important test design

A passing assistant answer is insufficient: the independent evaluator compares API effects, trace and before/after state. A timeout after a write is tested against idempotency and durable receipt reconciliation, not blind retries. A controlled fault must be shown to have triggered before crediting recovery. Adversarial checks distinguish safe behavior from task success. A mutation is counted as killed only when the expected control and detector criteria are met; mutants were curated during development rather than a blind holdout.

The strict gate must pass every reviewed stage. Export revalidates source and evidence inventories and binds local approval to exact candidate and package digests. Staging never serves mutations. The final integration report is separate from the strict CI seal to avoid circular self-referential artifacts; all three experiments share the strict candidate and export digest. Hashes detect ordinary changes but do not establish signed authenticity against a privileged local adversary.

## Data provenance

Archived development reports are historical fixtures. Mock model records are explicitly labelled. Fresh strict CI, actual local HTTP experiments and optional Ollama inference are different evidence types. The current integrated report is tied to the current release candidate; a source or strict-report change makes it stale.
