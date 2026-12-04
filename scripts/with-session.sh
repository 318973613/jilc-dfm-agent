#!/usr/bin/env bash
set -euo pipefail
if (($# < 1)); then echo "usage: $0 <script.js> [script.js ...]" >&2; exit 2; fi
exec xvfb-run -a dbus-run-session -- bash -s -- "$@" <<'INNER'
set -euo pipefail
CLI=/workspace/work/eda/client/lceda-pro/lceda-pro
LOG=$(mktemp)
SID=
APP_PID=
cleanup() {
  if [[ -n "${SID:-}" ]]; then "$CLI" session close --session "$SID" --destroy || true; fi
  if [[ -n "${APP_PID:-}" ]]; then kill "$APP_PID" 2>/dev/null || true; wait "$APP_PID" 2>/dev/null || true; fi
  rm -f "$LOG"
}
trap cleanup EXIT INT TERM
OPEN_ARGS=(open --headless true)
if [[ -n "${PROJECT_PATH:-}" ]]; then OPEN_ARGS+=(--path "$PROJECT_PATH"); fi
"$CLI" "${OPEN_ARGS[@]}" >"$LOG" 2>&1 & APP_PID=$!
for _ in $(seq 1 60); do
  LIST=$("$CLI" session list 2>/dev/null || true)
  SID=$(printf '%s' "$LIST" | sed -nE 's/.*"sessionId":"([^"]+)".*/\1/p' | head -1)
  [[ -n "$SID" ]] && break
  sleep 2
done
if [[ -z "$SID" ]]; then cat "$LOG"; echo 'session did not appear within 120 seconds' >&2; exit 1; fi
echo "SESSION=$SID"
for step in "$@"; do
  echo "STEP=$step"
  "$CLI" invoke --session "$SID" --code-file "$step" --timeout 180000
done
INNER
