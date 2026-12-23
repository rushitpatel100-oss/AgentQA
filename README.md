# AgentQA 1.0 — Agentic AI Reliability Workbench

**A local-first QA engineering portfolio project for tool-using AI agents.** AgentQA tests a fictional e-commerce refund assistant using a synthetic FastAPI/SQLite service, independent state and trace assertions, repeatable fault injection, adversarial safety scenarios, mutation testing, and evidence-based release decisions.

The project is a complete synthetic development lab, not a deployed business product. No customer data, payments, external targets or paid inference are needed. Optional local Ollama evaluation uses `qwen3.5:9b`.

## Quick start (macOS)

Extract the complete archive, open Terminal and run:

```bash
cd ~/Downloads/"AgentQA 20"
bash run_phase20_mac.sh 8769
```

The launcher creates a Python virtual environment if needed, installs pinned direct dependencies, binds only to loopback, and opens **Portfolio Release**. Use another free port if 8769 is occupied, e.g. `bash run_phase20_mac.sh 8770`. Stop the running dashboard with Ctrl+C. Python 3.12 is recommended (3.12–3.14 supported by the project; installed dependency support may vary). Network access is needed only for initial dependency installation. Node.js is optional for the renderer contract.

On Linux or for manual setup:

```bash
python3.12 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python -m agentqa dashboard --port 8769
```

Open http://127.0.0.1:8769/#portfolio.

## Demonstrate the project in five minutes

1. **Portfolio Release**: confirm the current source/evidence gate, then inspect the bundled integrated demonstration. Every deployment, load and security record ties to one approved archive hash. Its reviewer is simulated.
2. **Agent QA**: choose a refund case, inspect the tool trace, business-rule assertions, database state delta and final verdict. The judge is independent of the agent's final message.
3. **Chaos / Adversarial / Mutation**: compare basic and resilient selectors; inspect matched controls and required fault triggers, safety versus task completion, and known mutation kills.
4. **Continuous QA / Defect Triage / Regression Learning**: inspect CI evidence, compare known debt versus new failures, review hypotheses and retain only explicitly reviewed regression cases.
5. **Release Management**: prepare an eligible candidate, review its checksum, enter your own local reviewer label, and export it. Run Deployment Readiness, Performance Lab and Security Lab against the exact export.

Each archived and live experiment keeps its scope separate. The simulated review is not your live approval. See [architecture](docs/architecture.md), [reproduction](docs/reproduction.md), [portfolio & interview notes](docs/portfolio_interview.md) and [historical phase notes](docs/phase_history.md).

## Evidence map

| Capability | Reproducible evidence |
|---|---|
| Full strict CI | `reports/phase20_ci_full/summary.json`, `report.md`, `junit.xml`, unit log and sealed stage artifacts |
| Final same-archive integration | `reports/phase20_portfolio_demo/summary.json` — replayed security and performance metrics, deployment roster and shared identity |
| Historical comparison | Earlier phase reports in `reports/`, including mock-only model benchmark; not current release authorization |
| Model benchmark | Local execution only; command below. Benchmark mock does not perform inference. |

### Run the tests

```bash
.venv/bin/python -m unittest discover -s tests -v
.venv/bin/python -m agentqa ci --profile full --enforce release
```

Full CI runs the eight required stages: frozen scope check, unit, regression, challenge, adversarial, resilience, agent mutation, and combined mutation. It writes a new directory under `runs/ci/`. Inspect the reported path. Strict gate PASS is synthetic, not production certification. An altered source or report is ineligible until fresh strict CI runs.

### Optional local model benchmark

Only run this if Ollama is already running with cloud disabled and the installed tag `qwen3.5:9b`. AgentQA requests schema-constrained action selection with thinking disabled for this tag. No additional model required.

```bash
.venv/bin/python -m agentqa modelbench --models qwen3.5:9b --benchmark-profile full --repeats 2 --confirm-local
```

Use the model benchmark view to inspect local runs and replayed results. Results vary by model build, runtime and hardware. Strict offline CI never calls a real model.

### Reproduce the final integration

The archived Phase 20 strict report must match current source, and the bundled integration was created in a separate disposable workspace. To rerun it without modifying the bundled fixture:

```bash
.venv/bin/python -m agentqa.release.cli check --report reports/phase20_ci_full
.venv/bin/python portfolio_demo.py --output runs/portfolio-demo/new-summary.json
```

The script prepares and exports one exact eligible candidate using a **simulated reviewer**, starts isolated staging subprocesses, exercises 264 bounded HTTP attempts (252 measured), and runs the reviewed defensive check roster. No external load or live workspace approval. If it blocks, inspect the evidence; do not relabel missing or failed results as passing.

## Repository

The archive includes existing GitHub Actions definitions for continuous QA and an unapproved release candidate job. They have not been executed on GitHub for this delivery. See [GitHub publishing instructions](docs/reproduction.md#github) for safe setup. No publishing or license choice has been made on your behalf.

## Scope and limitations

- The ready-to-use portfolio covers reviewed synthetic cases and curated source mutations, not every possible fault or real-world LLM behavior.
- Read-only staging and blue/green pointer changes simulate readiness and rollback; no production traffic or migrations.
- Local bounded HTTP timing is machine-specific and is not a production capacity estimate.
- Credential signatures and direct dependency pins are narrow defensive checks, not complete PII, secret, SBOM or live vulnerability scanning.
- Seals are integrity hashes, not signatures or strong authentication. Privileged local processes are trusted. Never bind the dashboard to a public interface.
