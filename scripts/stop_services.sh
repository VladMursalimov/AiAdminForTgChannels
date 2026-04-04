#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
RUN_DIR="$ROOT_DIR/.run"

stop_pid_file() {
  local name="$1"
  local pid_file="$2"

  if [[ ! -f "$pid_file" ]]; then
    echo "$name is not running"
    return
  fi

  local pid
  pid="$(cat "$pid_file")"
  if kill -0 "$pid" >/dev/null 2>&1; then
    kill "$pid"
    echo "$name stopped (PID $pid)"
  else
    echo "$name PID file was stale ($pid)"
  fi

  rm -f "$pid_file"
}

stop_pid_file "Bot" "$RUN_DIR/bot.pid"
stop_pid_file "Manager" "$RUN_DIR/manager.pid"