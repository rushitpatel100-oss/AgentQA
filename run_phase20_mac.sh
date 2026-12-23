#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
if [ -x .venv/bin/python ]; then PY=.venv/bin/python
elif command -v python3.12 >/dev/null; then PY=python3.12
else PY=python3
fi
# Preserve the legacy optional positional port, but select a fallback automatically.
exec "$PY" start_agentqa.py --port "${1:-8769}"
