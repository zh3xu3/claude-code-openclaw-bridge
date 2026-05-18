#!/bin/bash
# WSL 端审批脚本 — 由 Windows hook 通过 wsl 调用
# 从 stdin 读取 Claude Code tool call JSON，决定是否需要移动端审批
#
# 优化要点:
#   - 消息极致精简: [6位id] 工具: 命令摘要 (单行, 省 token)
#   - allow-all 快速路径: 检查标记文件，有则直接放行跳过微信往返
#   - 无限等待微信回复（不超时）

set -e

read -r INPUT
TOOL_NAME=$(echo "$INPUT" | python3 -c "import json,sys; print(json.load(sys.stdin).get('tool_name',''))" 2>/dev/null || echo "")
COMMAND=$(echo "$INPUT" | python3 -c "import json,sys; print(json.load(sys.stdin).get('tool_input',{}).get('command',''))" 2>/dev/null || echo "")

# 只处理 Bash 工具调用
if [ "$TOOL_NAME" != "Bash" ] || [ -z "$COMMAND" ]; then
  exit 0
fi

# 始终跳过低风险操作（只读/信息类）
if echo "$COMMAND" | grep -qiE '^(echo|cat |head |tail |ls |dir |pwd|whoami|date|env |set |uname|hostname|type |which |whereis|man |info |true|false|test |\[\[)'; then
  exit 0
fi

if echo "$COMMAND" | grep -qiE '^(systemctl |service ).*(status|list|is-active|is-enabled)'; then
  exit 0
fi

ALLOW_ALL_FILE="/tmp/claude-approval-allow-all"
ALLOW_ALL_TTL=1800  # 30 分钟

# ── allow-all 快速路径 ──
if [ -f "$ALLOW_ALL_FILE" ]; then
  TS=$(cat "$ALLOW_ALL_FILE" 2>/dev/null || echo 0)
  NOW=$(date +%s)
  if [ $((NOW - TS)) -lt $ALLOW_ALL_TTL ]; then
    exit 0  # 放行
  else
    rm -f "$ALLOW_ALL_FILE"  # 过期清理
  fi
fi

# ── 生成短 ID ──
REQUEST_ID=$(echo "$COMMAND" | sha256sum | cut -c1-6)
RESPONSE_DIR="/tmp/claude-approval-response"
RESPONSE_FILE="$RESPONSE_DIR/$REQUEST_ID"
PENDING_FILE="$RESPONSE_DIR/${REQUEST_ID}.pending"
WECHAT_TARGET="o9cq805AyDoIMX_7zl17rPx_Q3z8@im.wechat"

# ── 命令行可视化缩减 ──
# 1) 去掉路径前缀噪音
# 2) 截断到 100 字符
SHORT_CMD=$(echo "$COMMAND" | sed 's|MSYS_NO_PATHCONV=1 ||g; s|wsl -d Ubuntu -- exec bash -c ||g' | head -c 100)
if [ "${#COMMAND}" -gt 100 ]; then
  SHORT_CMD="${SHORT_CMD}…"
fi

# ── 创建 pending 标记 ──
mkdir -p "$RESPONSE_DIR"
ESCAPED_CMD=$(echo "$COMMAND" | python3 -c "import json,sys; print(json.dumps(sys.stdin.read()))")
echo "{\"ts\":$(date +%s),\"cmd\":$ESCAPED_CMD}" > "$PENDING_FILE"

# ── 发送精简微信消息（唯一消耗 OpenClaw token 的地方）──
# 格式: [<6位id>] <工具名>: <简短摘要>
openclaw message send \
  --channel openclaw-weixin \
  --target "$WECHAT_TARGET" \
  --message "[${REQUEST_ID}] ${TOOL_NAME}: ${SHORT_CMD}" \
  > /dev/null 2>&1 || true

# ── 轮询等待响应（无限等待，直到微信回复）──
while true; do
  sleep 5

  if [ -f "$RESPONSE_FILE" ]; then
    RESULT=$(cat "$RESPONSE_FILE")
    rm -f "$RESPONSE_FILE" "$PENDING_FILE"
    if [ "$RESULT" = "approved" ]; then
      exit 0
    else
      >&2 echo "[HOOK] 用户拒绝: $SHORT_CMD"
      exit 1
    fi
  fi
done
