#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
RUN_DIR="$ROOT_DIR/.run"
LOG_DIR="$ROOT_DIR/logs"
PID_FILE="$RUN_DIR/manager.pid"
LOG_FILE="$LOG_DIR/manager.log"

mkdir -p "$RUN_DIR" "$LOG_DIR"
cd "$ROOT_DIR"

if [[ ! -f .venv/bin/activate ]]; then
  echo "Virtual environment not found: $ROOT_DIR/.venv"
  exit 1
fi

source .venv/bin/activate

if [[ -f "$PID_FILE" ]]; then
  EXISTING_PID="$(cat "$PID_FILE")"
  if kill -0 "$EXISTING_PID" >/dev/null 2>&1; then
    echo "Manager already running with PID $EXISTING_PID"
    exit 0
  fi
  rm -f "$PID_FILE"
fi

nohup streamlit run streamlit_app.py --server.headless true --browser.gatherUsageStats false >> "$LOG_FILE" 2>&1 &
echo $! > "$PID_FILE"
echo "Manager started with PID $(cat "$PID_FILE")"