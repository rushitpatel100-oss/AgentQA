#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
if command -v python3.12 >/dev/null 2>&1; then
  PY=python3.12
else
  PY=python3
fi
"$PY" -c 'import sys; print("Python:", sys.version.split()[0]); assert (3,12) <= sys.version_info[:2] < (3,15), "Use Python 3.12–3.14; 3.12 recommended and tested."'
"$PY" -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python -m unittest discover -s tests -v
.venv/bin/python -m agentqa demo
.venv/bin/python -m agentqa agent
.venv/bin/python -m agentqa qa
echo "Setup complete. Run: bash run_dashboard_mac.sh or bash run_adversarial_mac.sh or bash run_modelbench_mac.sh --mock or bash run_ci_mac.sh"
