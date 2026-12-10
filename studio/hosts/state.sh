#!/usr/bin/env sh
# studio-flow 状态注入脚本：供 SessionStart / UserPromptSubmit hook 调用
ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
cd "$ROOT" 2>/dev/null || exit 0
if [ -f "./studio/run" ]; then
  ./studio/run status 2>/dev/null | head -20
fi
