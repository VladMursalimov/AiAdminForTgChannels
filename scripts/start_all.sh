#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"

"$ROOT_DIR/scripts/start_bot.sh"
"$ROOT_DIR/scripts/start_manager.sh"

echo "Bot and manager startup requested"