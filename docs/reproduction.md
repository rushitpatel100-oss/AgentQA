# Reproduce and publish

## Local execution

Install Python 3.12 and use the shared Windows, macOS or Linux launcher in README. In a fresh workspace, the dashboard serves on loopback. Test smoke using the Agent evaluation view with a resilient selector and a single refund case, then inspect its evidence. All state is synthetic.

For a command-line full release gate:

```bash
.venv/bin/python -m agentqa ci --profile full --enforce release
```

Copy the reported concrete output directory into this command (do not overwrite a prior report):

```bash
.venv/bin/python -m agentqa.release.cli check --report PATH_TO_NEW_CI_REPORT
.venv/bin/python -m agentqa.release.cli candidate --report PATH_TO_NEW_CI_REPORT --output-dir runs/new-candidate
```

A new live CI run can be selected in Release Management. The archived demo is deliberately separate; source changes need new evidence. The integrated demonstration command uses the packaged current Phase 20 archive report. To regenerate that archive after deliberate source changes, retain the old report elsewhere, then run strict CI into a fresh `reports/phase20_ci_full` (directory must not exist). Review the resulting evidence before running `portfolio_demo.py` with a fresh output path. Do not overwrite an existing sealed result.

Optional renderer contract (Node.js required): `PYTHONPATH=. .venv/bin/python scripts/dashboard_render_contract.py`. This exercises data-backed render functions using a minimal synthetic DOM; it is not visual browser testing. For a manual browser acceptance test, open each view, select an archive, inspect evidence, create a local Agent QA job, and confirm run history updates.

### Model benchmark

Check the local Ollama process and already installed model first; don't start a duplicate server. Confirm cloud is disabled; if it is not, stop the current Ollama process/app and start with `OLLAMA_NO_CLOUD=1 ollama serve` in a separate terminal. Do not proceed if the installed service exposes cloud models or the required local model is absent.

```bash
ollama list
.venv/bin/python -m agentqa modelbench --models qwen3.5:9b --benchmark-profile full --repeats 2 --confirm-local
```

Confirm the server configuration locally before running the benchmark. The confirmation flag is an operator assertion, not an independent network isolation certificate. No other local model is needed. Archived model mock evidence does not validate local inference.

## GitHub

The package is a standalone repository layout, not a published repository. Create an empty private repository on your GitHub account first; decide whether to make it public and what licensing terms you intend. Review every file for private information before sharing. Do not add your live runs, virtual environment, model weights or real secrets.

Inside the extracted folder:

```bash
git init -b main
git add .
git status --short
git diff --cached --stat
git commit -m "AgentQA 1.0 portfolio release"
git remote add origin https://github.com/YOUR_USERNAME/YOUR_REPO.git
git push -u origin main
```

Replace the remote placeholder with your actual repository. Keep the `reports/` historical fixtures: the integrity inventory uses them and tests can replay them. Root workspace `runs/` is ignored, while nested historical evidence is retained. The included workflows run on pull requests/pushes and on manual dispatch; tagged releases build a verified unapproved candidate. They have read-only repository permissions and publish no production deployment. Review workflow results before using a release tag.

If a GitHub action or a dependency version becomes unavailable, update it intentionally, rerun strict tests and regenerate evidence. Do not modify an existing report to make it eligible.

## Before sharing

- Check that all files required by the verified report are present.
- Run the release check and unit suite after extraction.
- Run the optional model locally and retain the real raw output privately if sharing performance claims.
- Confirm screenshots show synthetic data and no personal paths. Only publish a project when you choose and own the sharing rights.
