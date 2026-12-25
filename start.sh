#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "$0")"

# Backend stays on loopback; the Streamlit UI on 0.0.0.0 is the public entrypoint.
uvicorn app.main:app --host 127.0.0.1 --port 8000 --workers 1 &
UVICORN_PID=$!

cleanup() {
  kill "$UVICORN_PID" 2>/dev/null || true
  wait "$UVICORN_PID" 2>/dev/null || true
}
trap cleanup TERM INT EXIT

health_ok() {
  python - <<'PY'
import sys
import urllib.request

try:
    with urllib.request.urlopen("http://127.0.0.1:8000/health", timeout=1) as resp:
        sys.exit(0 if resp.status == 200 else 1)
except Exception:
    sys.exit(1)
PY
}

deadline=$((SECONDS + 30))
until health_ok; do
  if (( SECONDS >= deadline )); then
    echo "API did not become healthy within 30s" >&2
    exit 1
  fi
  sleep 0.5
done

export GUARDRAIL_API=http://127.0.0.1:8000

exec streamlit run ui/dashboard.py --server.port "${PORT:-7860}" --server.address 0.0.0.0 --server.headless true --browser.gatherUsageStats false
