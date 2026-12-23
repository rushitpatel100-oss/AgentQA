# Implementation sequence and Definition of Done
**Next:** Phase 1, step A. Specification only; no app dependencies installed.

| Step | Deliverable | Exit test |
|---|---|---|
| A | Repo skeleton, pinned Python environment, fixture/migration | Clean install, isolated seed, pytest command, no credentials |
| B | Refund policies and service | Boundary, ownership, approval, money, claim/idempotency tests |
| C | FastAPI and HTTPX adapter | API contract conformance, happy and error paths |
| D | Offline basic/resilient agents | First eligible refund, no paid model, trace |
| E | Runner, snapshots, independent verifier | Case -> trace+state+verdict, known false success fails |
| F | Fault gateway before/after commit | Trigger evidence, matched control, correct recovery |
| G | Mutation/replay | Duplicate mutant fails, valid paths pass, recorded rescore |
| H | Report & gate | Verdicts, provenance, critical failure blocks |
| I | Finish P0 | RTM checks resolved, deterministic suite |
| J | P1 expansion | QA planner, analyst, mutation, memory/RAG, adversarial, dashboard, MCP, live model |
| K | 100 case benchmark / v1 | Reviewed grouped cases, experiments, reproducible README, measured claims |

A–H first slice; 8–12 hour estimate initial demonstration, 25–40 hours core MVP; full portfolio release estimated 100–150 hours, not promised. Every step: tests, minimum implementation, run, verify artifacts, fix, checkpoint. Dashboard after engine. Pin compatible stable Python/dependencies after verifying environment, support Mac and Windows. No paid calls without budget authorization.

At next checkpoint: fixture, actual tests/pass/fail, first reproducible run, limitations, exact next step. No claims from unexecuted tests.
