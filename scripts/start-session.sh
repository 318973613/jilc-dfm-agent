#!/usr/bin/env bash
set -euo pipefail
CLI=/workspace/work/eda/client/lceda-pro/lceda-pro
LOG=/workspace/work/eda/samples/session.log
PID=/workspace/work/eda/samples/session-wrapper.pid
if [[ -f "$PID" ]] && kill -0 "$(cat "$PID")" 2>/dev/null; then
  echo "session wrapper already running: $(cat "$PID")"
  exit 0
fi
nohup xvfb-run -a dbus-run-session -- bash -c '"$1" open --headless true; exec sleep infinity' _ "$CLI" >"$LOG" 2>&1 </dev/null &
echo $! > "$PID"
echo "started wrapper pid $(cat "$PID"), log $LOG"
