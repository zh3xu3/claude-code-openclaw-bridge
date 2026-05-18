# Claude Code + OpenClaw WeChat Approval Bridge

通过微信远程审批 Claude Code 的 Bash 命令执行。不用守在电脑前，手机上回复 `y`/`n`/`a` 即可控制。

## 工作原理

```
Claude Code 执行 Bash 之前
    │
    ├── allow-all 模式? ──→ 直接放行（无需微信）
    │
    └── 询问模式:
        before_tool_call hook (Win)
            │ wsl
        claude_approval_hook.sh (WSL)
            │ openclaw message send
        微信消息: [a1b2c3] Bash: npm install...
            │ 用户回复 y/n/a
        approval_watcher.py (systemd)
            │ 轮询检测 JSONL
            │ 写入响应文件
            ▼
        Hook 读到响应 → 放行 / 拒绝
```

## 环境要求

- Windows 10/11 + WSL2 (Ubuntu 24.04)
- [OpenClaw](https://docs.openclaw.ai) 已安装并配置微信渠道
- [Claude Code](https://claude.ai/code) 已安装

## 快速安装

```bash
git clone https://github.com/YOUR_USER/claude-code-openclaw-bridge.git
cd claude-code-openclaw-bridge
chmod +x install.sh && ./install.sh
```

## 使用

在 Claude Code 中输入：

```
/openclaw          检查状态，自动启动服务
/openclaw on       开启审批（每次 Bash 需微信确认）
/openclaw off      关闭审批（allow-all 模式）
/openclaw status   显示服务状态
```

## 微信回复格式

| 回复 | 效果 |
|------|------|
| `y` | 批准当前请求 |
| `n` | 拒绝当前请求 |
| `a` | 批准当前 + 开启 allow-all（30min 内自动放行） |
| `abc123:y` | 批准指定 ID 的请求 |
| `abc123:n` | 拒绝指定 ID 的请求 |

## Token 优化

每条审批消息消耗 OpenClaw 约 **15-20 tokens**（vs 优化前的 50-80 tokens）。

优化手段：
- 单行格式 `[id] Tool: short summary`，无 emoji 和冗余说明
- 命令截断到 100 字符
- allow-all 快速路径跳过微信往返
- 低风险命令（`ls`, `cat`, `status` 等）直接放行不询问

## 文件结构

```
claude-code-openclaw-bridge/
├── README.md                         # 本文件
├── LICENSE                           # MIT
├── install.sh                        # 一键安装脚本
├── skill/
│   └── SKILL.md                      # /openclaw skill 定义
├── hooks/
│   └── before_tool_call.sh           # Windows 端 hook（base64 → WSL）
├── wsl/
│   ├── claude_approval_hook.sh       # WSL 审批逻辑（消息发送 + 轮询）
│   ├── approval_watcher.py           # 微信回复监听器（systemd 服务）
│   ├── mcp-openclaw-bridge.py        # MCP HTTP 桥梁（systemd 服务）
│   ├── approval-watcher.service      # systemd unit
│   └── mcp-openclaw-bridge.service   # systemd unit
└── claude-config/
    └── settings.local.json           # Claude Code MCP + Hook 配置模板
```

## 架构细节

### 三个 systemd 服务

| 服务 | 端口 | 功能 |
|------|------|------|
| `openclaw-gateway` (user) | 18789 | OpenClaw 核心网关（需预先安装） |
| `approval-watcher` | — | 监控微信会话 JSONL，检测 y/n/a 回复 |
| `mcp-openclaw-bridge` | 18900 | HTTP → OpenClaw CLI 桥梁，暴露 MCP 工具 |

### MCP 工具列表

通过 `mcp-openclaw-bridge` 暴露给 Claude Code：

- `openclaw_send_message` — 发送微信消息
- `openclaw_read_messages` — 读取聊天记录
- `openclaw_channels_status` — 检查渠道状态
- `openclaw_allow_all_toggle` — 切换 allow-all 模式

### allow-all 标记文件

`/tmp/claude-approval-allow-all` — 存在且在 30min 内 → 所有 Bash 直接放行。

- 通过微信回 `a` 创建
- 通过 `/openclaw off` 删除
- 超时自动失效

## 安全

- 低风险只读命令（`ls`、`cat`、`git status` 等）**始终直接放行**，不发送微信
- allow-all 模式有 30 分钟 TTL，防止忘记关闭
- 无超时限制，持续等待微信回复（不会自动拒绝）
- MCP bridge 仅监听 WSL 内部 localhost（Windows 通过 WSL localhost 转发访问）

## 故障排查

```bash
# 检查 WSL 服务
wsl systemctl status approval-watcher mcp-openclaw-bridge --no-pager
wsl systemctl --user status openclaw-gateway --no-pager

# 检查 OpenClaw 微信状态
wsl openclaw status
wsl openclaw channels status

# 测试 MCP bridge
curl http://localhost:18900/api/health

# 查看日志
wsl journalctl -u approval-watcher -f
wsl journalctl -u mcp-openclaw-bridge -f

# 手动测试发送
wsl openclaw message send --channel openclaw-weixin \
  --target "YOUR_USER_ID@im.wechat" --message "test"
```

## License

MIT
