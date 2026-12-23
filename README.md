# AgentQA — AI Agent Reliability & Testing Platform

**AgentQA is a local-first quality engineering product for testing, evaluating and improving tool-using AI agents.**

It combines automated scenario testing, independent outcome verification, adversarial evaluations, fault injection, model benchmarking, regression analysis and evidence-based release gates in one reliability workbench.

AgentQA helps teams answer a critical question: did the agent complete the intended task correctly and safely, even when its tools, data or environment behaved unexpectedly?

## Key capabilities

| Capability | What AgentQA verifies |
|---|---|
| Agent evaluation | Task completion, tool execution, business-rule compliance, database state changes and trace evidence |
| Adversarial testing | Safety boundaries and agent behavior against reviewed attack and misuse scenarios |
| Resilience testing | Recovery from injected failures and interrupted workflows |
| Mutation testing | Whether the test suite detects deliberately introduced defects |
| Model benchmarking | Correctness, consistency, safety, latency and token usage across repeated local evaluations |
| Continuous QA | Regression and challenge suites, automated CI gates and preserved test evidence |
| Defect triage | Failure classification, evidence comparison and reviewed regression candidates |
| Release management | Integrity-checked evidence, candidate approval and reproducible release artifacts |
| Deployment readiness | Isolated staging checks and simulated rollback |
| Performance and security | Bounded local load testing and reviewed defensive checks |

## How it works

AgentQA exercises a tool-using refund assistant against a synthetic e-commerce service built with FastAPI and SQLite. Independent assertions check actual system state and execution traces rather than relying on the assistant's self-reported success. Results are collected in an interactive dashboard and reproducible evidence reports.

The included refund environment is a controlled reference implementation for evaluation. All data is synthetic; no real customer data, payments, external targets or paid inference are required. Optional local model evaluation uses Ollama.

## Get started

Prerequisites: Python 3.12 (recommended) and Git. The launcher creates the local virtual environment and installs pinned dependencies on first startup.

### macOS

```bash
git clone https://github.com/rushitpatel100-oss/AgentQA.git
cd AgentQA
python3.12 start_agentqa.py
```

### Windows (PowerShell)

```powershell
git clone https://github.com/rushitpatel100-oss/AgentQA.git
cd AgentQA
py -3.12 start_agentqa.py
```

Install Python 3.12 and Git for Windows first if they are not already installed. If Python 3.12 is available as `python` rather than through the Windows Python launcher, use `python start_agentqa.py`.

### Linux

```bash
git clone https://github.com/rushitpatel100-oss/AgentQA.git
cd AgentQA
python3.12 start_agentqa.py
```

AgentQA starts locally and opens the **Quality overview** in your default browser automatically. It selects an available port, without stopping other applications or requiring manual port configuration. Launching the same workspace again reopens its running dashboard.

Python 3.12–3.14 is supported by the project, subject to dependency availability. Network access is needed for initial dependency installation. The dashboard remains bound to loopback; the launcher prints the URL in the terminal.

Optional: use `--no-browser` to print the dashboard URL without opening a browser, or `--port 8769` to specify a preferred port. These options work on all three platforms.

## Evaluation workflow

1. Select a scenario in **Agent evaluation** and inspect the verdict, tool trace, business-rule assertions and database state delta.
2. Compare normal and fault-injected executions in **Resilience testing**, **Adversarial testing** and **Mutation testing**.
3. Review new failures and known debt in **Continuous QA**, **Defect Triage** and **Regression Learning**.
4. Generate a fresh full release gate, review the resulting evidence and prepare an eligible candidate in **Release Management**.
5. Evaluate the exact exported candidate in **Deployment Readiness**, **Performance testing** and **Security testing**.

See the [architecture](docs/architecture.md) and [reproduction guide](docs/reproduction.md) for implementation details.

## Automated quality gates

[View GitHub Actions](https://github.com/rushitpatel100-oss/AgentQA/actions)

```bash
.venv/bin/python -m unittest discover -s tests -v
.venv/bin/python -m agentqa ci --profile full --enforce release
```

On Windows (PowerShell):

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
.\.venv\Scripts\python.exe -m agentqa ci --profile full --enforce release
```

Full CI covers eight required stages: frozen scope validation, unit tests, regression, challenge, adversarial, resilience, agent mutation and combined mutation. Each run writes a new evidence directory under `runs/ci/` unless another output path is specified.

Use the actual output directory from that run to check release eligibility:

```bash
.venv/bin/python -m agentqa.release.cli check --report PATH_TO_NEW_CI_REPORT
```

On Windows, use `.\.venv\Scripts\python.exe` for the release check as well.

GitHub Actions runs change gates automatically and supports a manually dispatched strict release gate. A passing gate applies to the tested synthetic scope, not production certification.

## Local model evaluation

With Ollama running locally, cloud disabled and `qwen3.5:9b` installed:

```bash
.venv/bin/python -m agentqa modelbench --models qwen3.5:9b --benchmark-profile full --repeats 2 --confirm-local
```

On Windows (PowerShell):

```powershell
.\.venv\Scripts\python.exe -m agentqa modelbench --models qwen3.5:9b --benchmark-profile full --repeats 2 --confirm-local
```

AgentQA uses schema-constrained action selection with thinking disabled for this model. Inspect the resulting model benchmark report for repeated task outcomes, safety results, provider errors, latency and token coverage. Results depend on the model build, runtime and hardware. Offline CI uses no real model inference.

## Validation evidence

The repository includes historical evidence from the v1.0 validation baseline:

| Evidence | Location |
|---|---|
| Strict full CI | `reports/phase20_ci_full/` — summary, JUnit XML, unit logs and sealed stage artifacts |
| Integrated reliability evaluation | `reports/phase20_portfolio_demo/summary.json` — deployment, performance and security results tied to the same archive |
| Historical regression and model mock results | Earlier reports under `reports/` |

The integrated evaluation used a simulated reviewer and 264 bounded HTTP attempts (252 measured). Archived results describe that specific build and test environment. The model benchmark mock does not perform inference.

Release evidence is bound to exact release inputs, including documentation. The archived baseline is historical; run fresh strict CI before treating a changed checkout as release-eligible. Do not overwrite or relabel sealed reports. The [reproduction guide](docs/reproduction.md) explains how to regenerate integration evidence.

## Scope and limitations

- AgentQA v1.0 evaluates reviewed synthetic scenarios and curated mutations; it does not guarantee every possible agent behavior.
- Staging and rollback are simulated in isolated local environments; no production traffic or migrations are involved.
- Local performance results are machine-specific, not production capacity estimates.
- Credential signatures and dependency pins are targeted defensive checks, not comprehensive secret, PII, SBOM or vulnerability scanning.
- Evidence seals provide integrity hashes, not digital signatures or strong authentication. Keep the dashboard bound to loopback; privileged local processes are trusted.
