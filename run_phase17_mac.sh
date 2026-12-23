#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
if [ ! -x .venv/bin/python ]; then
  if command -v python3.12 >/dev/null; then PY=python3.12; else PY=python3; fi
  "$PY" -c 'import sys; assert (3,12)<=sys.version_info[:2]<(3,15), "Use Python 3.12–3.14"'
  "$PY" -m venv .venv
  .venv/bin/python -m pip install -r requirements.txt
fi
PORT="${1:-8765}"
.venv/bin/python -c 'import socket,sys; p=int(sys.argv[1]); assert 1024<=p<=65535; s=socket.socket(); s.bind(("127.0.0.1",p)); s.close()' "$PORT" || {
  echo "Dashboard port unavailable. Stop the old dashboard or run bash run_phase17_mac.sh 8766." >&2
  exit 1
}
.venv/bin/python -m agentqa dashboard --port "$PORT" &
pid=$!
trap 'kill "$pid" 2>/dev/null || true' EXIT
trap 'exit 130' INT
trap 'exit 143' TERM
url="http://127.0.0.1:$PORT"
for attempt in {1..30}; do
  if curl -fsS "$url/api/config" >/dev/null 2>&1; then
    echo "Deployment readiness: $url/#deployment"
    open "$url/#deployment" || true
    wait "$pid"
    exit $?
  fi
  if ! kill -0 "$pid" 2>/dev/null; then wait "$pid"; exit $?; fi
  sleep 1
done
echo "Dashboard did not become ready." >&2
exit 1
