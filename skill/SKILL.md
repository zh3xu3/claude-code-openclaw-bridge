---
name: openclaw
description: 管理 OpenClaw 微信审批桥梁。启动/停止服务、切换审批模式、查看状态。
---

# /openclaw — OpenClaw 微信审批桥梁

## 使用方式

```
/openclaw          检查服务状态，未运行则自动启动
/openclaw on       启用移动端审批（每次 Bash 需微信确认）
/openclaw off      关闭审批，直接执行（同 allow-all）
/openclaw status   显示所有服务状态
/openclaw help     显示此帮助
```

## 执行逻辑

### 1. 检查并启动服务

通过 WSL 检查以下 3 个服务，未运行则启动：

```
MSYS_NO_PATHCONV=1 wsl -d Ubuntu -- exec bash -c "
  systemctl status approval-watcher --no-pager 2>&1
  systemctl status mcp-openclaw-bridge --no-pager 2>&1
  systemctl --user status openclaw-gateway --no-pager 2>&1
"
```

如果 approval-watcher 或 mcp-openclaw-bridge 未运行：
```
sudo systemctl enable --now approval-watcher mcp-openclaw-bridge
```

如果 openclaw-gateway 未运行：
```
systemctl --user enable --now openclaw-gateway
```

### 2. 配置 Claude Code Hook

确保障碍 hook 已部署：

- Windows hook 文件: `~/.claude/hooks/before_tool_call.sh`
- 如不存在，从安装包复制

### 3. 状态报告

汇总并报告：
- 3 个服务的运行状态
- WeChat 渠道连接状态
- 当前审批模式（询问中 / allow-all）
- MCP bridge 可访问性

## 审批模式

| 模式 | 微信消息 | 用户操作 | 说明 |
|------|----------|----------|------|
| 询问模式 | `[a1b2c3] Bash: npm install...` | 回 y/n | 默认，每条 Bash 需确认 |
| allow-all | 无 | 无需操作 | 回 `a` 开启，30min 有效 |

## 关键路径

| 文件 | 位置 |
|------|------|
| Windows hook | `~/.claude/hooks/before_tool_call.sh` |
| WSL 审批脚本 | `/usr/local/bin/claude_approval_hook.sh` |
| WSL 监听器 | `/usr/local/bin/approval_watcher.py` |
| MCP Bridge | `/usr/local/bin/mcp-openclaw-bridge.py` |
| allow-all 标记 | `/tmp/claude-approval-allow-all` |
| 审批响应目录 | `/tmp/claude-approval-response/` |
