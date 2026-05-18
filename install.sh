#!/bin/bash
# ============================================================
#  Claude Code + OpenClaw 微信审批桥梁 — 一键安装脚本
# ============================================================
#  环境要求:
#    - Windows 10/11 + WSL2 Ubuntu
#    - OpenClaw 已安装并登录微信渠道
#    - Claude Code 已安装
#
#  安装:
#    chmod +x install.sh && ./install.sh
#
#  安装后:
#    在 Claude Code 中输入 /openclaw 即可管理
# ============================================================
set -e

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
echo "=== Claude Code + OpenClaw Bridge 安装 ==="

# ── 1. WSL 端脚本 ──
echo "[1/5] 部署 WSL 脚本到 /usr/local/bin/ ..."
MSYS_NO_PATHCONV=1 wsl -d Ubuntu -- exec bash -c "
  cat > /usr/local/bin/claude_approval_hook.sh << 'INNEREOF'
$(cat "$SCRIPT_DIR/wsl/claude_approval_hook.sh")
INNEREOF
  chmod +x /usr/local/bin/claude_approval_hook.sh
" 2>&1

MSYS_NO_PATHCONV=1 wsl -d Ubuntu -- exec bash -c "
  cat > /usr/local/bin/approval_watcher.py << 'INNEREOF'
$(cat "$SCRIPT_DIR/wsl/approval_watcher.py")
INNEREOF
  chmod +x /usr/local/bin/approval_watcher.py
" 2>&1

MSYS_NO_PATHCONV=1 wsl -d Ubuntu -- exec bash -c "
  cat > /usr/local/bin/mcp-openclaw-bridge.py << 'INNEREOF'
$(cat "$SCRIPT_DIR/wsl/mcp-openclaw-bridge.py")
INNEREOF
  chmod +x /usr/local/bin/mcp-openclaw-bridge.py
" 2>&1

# ── 2. Systemd 服务 ──
echo "[2/5] 安装 WSL systemd 服务 ..."
MSYS_NO_PATHCONV=1 wsl -d Ubuntu -- exec bash -c "
  cat > /etc/systemd/system/approval-watcher.service << 'INNEREOF'
$(cat "$SCRIPT_DIR/wsl/approval-watcher.service")
INNEREOF

  cat > /etc/systemd/system/mcp-openclaw-bridge.service << 'INNEREOF'
$(cat "$SCRIPT_DIR/wsl/mcp-openclaw-bridge.service")
INNEREOF

  systemctl daemon-reload
  systemctl enable --now approval-watcher mcp-openclaw-bridge
" 2>&1

# ── 3. Windows Hook ──
echo "[3/5] 安装 Claude Code hook ..."
mkdir -p "$HOME/.claude/hooks"
cp "$SCRIPT_DIR/hooks/before_tool_call.sh" "$HOME/.claude/hooks/before_tool_call.sh"
chmod +x "$HOME/.claude/hooks/before_tool_call.sh"

# ── 4. Claude Code Skill ──
echo "[4/5] 安装 /openclaw skill ..."
mkdir -p "$HOME/.claude/skills/openclaw"
cp "$SCRIPT_DIR/skill/SKILL.md" "$HOME/.claude/skills/openclaw/SKILL.md"

# ── 5. Claude Code 配置 ──
echo "[5/5] 更新 Claude Code MCP 配置 ..."
CLAUDE_SETTINGS="$HOME/.claude/settings.local.json"
CONFIG_SNIPPET="$SCRIPT_DIR/claude-config/settings.local.json"

if [ -f "$CLAUDE_SETTINGS" ]; then
  echo "  现有 settings.local.json 已存在, 请手动合并 MCP 配置:"
  echo "  参考文件: $CONFIG_SNIPPET"
else
  cp "$CONFIG_SNIPPET" "$CLAUDE_SETTINGS"
  chmod 600 "$CLAUDE_SETTINGS"
  echo "  已创建 settings.local.json"
fi

echo ""
echo "=== 安装完成! ==="
echo ""
echo "快速验证:"
echo "  1. wsl systemctl status approval-watcher mcp-openclaw-bridge --no-pager"
echo "  2. wsl openclaw channels status"
echo "  3. curl -s http://localhost:18900/api/health"
echo "  4. 在 Claude Code 输入 /openclaw 检查状态"
echo ""
echo "审批回复: y=批准  n=拒绝  a=全部批准(30min)"
