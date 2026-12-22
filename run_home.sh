#!/usr/bin/env bash
set -euo pipefail
PROJECT_DIR="$(cd "$(dirname "$0")" && pwd)"

echo "💧 启动《矿泉水的家》核心系统（3D 动态壁纸 + 独立生命心跳引擎）..."
# Godot schedules the heartbeat so starting from either launcher behaves identically.
if [[ "$(uname -s)" == Darwin && $# -eq 0 ]]; then
  exec /usr/bin/python3 -B "$PROJECT_DIR/scripts/desktop_session.py"
fi
exec godot --path "$PROJECT_DIR" "$@"
