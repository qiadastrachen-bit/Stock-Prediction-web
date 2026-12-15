#!/usr/bin/env bash
# Start/restart the course web service without touching system-wide state.
# Usage (server): bash scripts/start_server.sh
# Optional env: PORT, MARKET_PROVIDER, PID_FILE, LOG_FILE, TMPDIR
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

# Do not silently replace a systemd-managed instance with a nohup process.
if command -v systemctl >/dev/null 2>&1; then
  if systemctl --user is-enabled --quiet stock-web.service 2>/dev/null \
     || systemctl --user is-active --quiet stock-web.service 2>/dev/null; then
    echo "stock-web.service is enabled/active; use: systemctl --user restart stock-web.service" >&2
    exit 1
  fi
fi

PORT="${PORT:-22949}"
MARKET_PROVIDER="${MARKET_PROVIDER:-sina}"
TMPDIR="${TMPDIR:-$ROOT/.tmp}"
PID_FILE="${PID_FILE:-$ROOT/server.pid}"
LOG_FILE="${LOG_FILE:-$ROOT/server.log}"
APP="${APP:-app.main:app}"

mkdir -p "$TMPDIR"
export MARKET_PROVIDER TMPDIR

if [[ -f "$PID_FILE" ]]; then
  old="$(cat "$PID_FILE" 2>/dev/null || true)"
  if [[ -n "$old" ]] && ps -p "$old" -o args= 2>/dev/null | grep -q 'uvicorn'; then
    kill -TERM "$old" || true
    sleep 3
  fi
fi

nohup "$ROOT/.venv/bin/python" -m uvicorn "$APP" --host 0.0.0.0 --port "$PORT" >"$LOG_FILE" 2>&1 </dev/null &
echo $! >"$PID_FILE"
echo "started pid $(cat "$PID_FILE") port $PORT"
