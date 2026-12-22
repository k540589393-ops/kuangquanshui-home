#!/usr/bin/env bash
set -euo pipefail
PROJECT_DIR="$(cd "$(dirname "$0")" && pwd)"
if [[ "$(uname -s)" == Darwin && $# -eq 0 ]]; then
  exec /usr/bin/python3 -B "$PROJECT_DIR/scripts/desktop_session.py"
fi
exec godot --path "$PROJECT_DIR" "$@"
