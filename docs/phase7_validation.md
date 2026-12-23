# Phase 7 — Validation evidence

## Executed checks

Python 3.12.16 on Linux. All **210 unittest tests passed** (201 inherited + 9 dashboard
integration tests). See `reports/unittest_phase7.txt`. Dashboard integration checks include
all 138 historical report items: 131 verified evidence envelopes and 7 explicitly unavailable
combined-matrix witnesses, no invalid or failed reads. Other tests cover independent state
diffs, verified fault proof, allowlisted inputs, same-origin guard, one live QA experiment
and one matched selected-fault chaos experiment, exact review approval and one live reviewed
workflow execution, tampered/missing evidence, restart handling.

Full mutation and bundled planner jobs were also dispatched through the real API and completed.
See `reports/phase7_dashboard/benchmark_dispatch.json`:
- Mutation 68/68 completed artifact units: 51/51 known oracle challenges matched, 14/17
  executable source mutants killed by agent QA alone; gate BLOCKED.
- Planner 29/29 completed units: 12 workflow cases, 17 curated mutants killed in combined suite;
  scoped planner and combined mutation gate PASS.

Node syntax check passed. Data-backed frontend render-function smoke passed for the overview,
report views, review states, detail render functions and experiment options (minimal synthetic DOM,
not a browser test). See `reports/phase7_dashboard/ui_contract.txt`.
Shell startup scripts passed bash syntax checking.

## Browser limitation

Playwright was present but its Chromium launcher pointed to an absent executable, so the
headless browser smoke could not launch. No browser screenshots, real browser interaction,
visual regression, mobile layout certification or Mac execution are claimed. The CSS is responsive
by design but not visually validated. A portable optional Playwright test is included; it needs
a working installed Chromium and is not a normal runtime dependency.
To run from the extracted project with a working browser installation:

    .venv/bin/python -m pip install playwright
    .venv/bin/python -m playwright install chromium
    PYTHONPATH=. .venv/bin/python scripts/dashboard_browser_smoke.py

Or set AGENTQA_CHROMIUM to the path of a compatible already-installed Chromium executable.
The smoke test uses a temporary job workspace and writes screenshots under runs/dashboard_browser_smoke/.
Optional render contract: PYTHONPATH=. python scripts/dashboard_render_contract.py (Node required).
Full benchmark dispatch: PYTHONPATH=. python scripts/dashboard_integration_smoke.py.

## Interpretation

The historical baseline and repeated benchmark use curated development cases/mutants, not a
blind holdout. A PASS is scoped to the relevant tests, not a production certification.
Chaotic fault recovery remains unresolved for three verified required faults under the
resilient selector; the historical chaos gate remains BLOCKED. No live model or real external
transaction is involved. The dashboard does not fix those underlying resilience failures.
The local queue polls artifact counts; it does not stream live tool events or support remote workers.
