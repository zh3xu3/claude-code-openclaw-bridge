#!/bin/bash
# Claude Code before_tool_call hook — 移动端审批
# 通过 base64 编码将 stdin JSON 传入 WSL，执行审批逻辑
#
# 架构:
#   Claude Code (Win) → base64 → wsl → claude_approval_hook.sh
#                                                     ├── allow-all 检查
#                                                     ├── 发微信 (OpenClaw)
#                                                     └── 轮询 y/n/a 回复

set -e

INPUT_B64=$(base64 < /dev/stdin 2>/dev/null || echo "")

if [ -z "$INPUT_B64" ]; then
  exit 0
fi

MSYS_NO_PATHCONV=1 wsl -d Ubuntu -- exec bash -c \
  "echo '$INPUT_B64' | base64 -d | /usr/local/bin/claude_approval_hook.sh"
exit $?
