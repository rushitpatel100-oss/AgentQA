#!/usr/bin/env bash
set -eu
cd "$(dirname "$0")"
if [ ! -x .venv/bin/python ]; then
  if command -v python3.12 >/dev/null; then PY=python3.12; else PY=python3; fi
  "$PY" -c 'import sys; sys.exit(0 if (3,12)<=sys.version_info[:2]<(3,15) else "Use Python 3.12–3.14")'
  "$PY" -m venv .venv
fi
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python check_investigation.py
if [ "${1:-}" = "--view" ]; then
  open reports/phase11_ci_full/investigation.html
  exit 0
fi
log=$(mktemp)
trap 'rm -f "$log"' EXIT
set +e
.venv/bin/python -u investigate.py | tee "$log"
code=${PIPESTATUS[0]}
set -e
file=$(tail -n 1 "$log")
if [[ "$file" == "$PWD"/runs/ci/ci-*/investigation.html && -f "$file" ]]; then
  open "$file"
  if [ "$code" = 1 ]; then echo "Investigation finished. Release remains blocked. Review the findings in your browser."; fi
fi
exit "$code"
