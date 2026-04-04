#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
RUN_DIR="$ROOT_DIR/.run"
LOG_DIR="$ROOT_DIR/logs"
PID_FILE="$RUN_DIR/bot.pid"
LOG_FILE="$LOG_DIR/bot.log"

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
    echo "Bot already running with PID $EXISTING_PID"
    exit 0
  fi
  rm -f "$PID_FILE"
fi

nohup python main.py >> "$LOG_FILE" 2>&1 &
echo $! > "$PID_FILE"
echo "Bot started with PID $(cat "$PID_FILE")"