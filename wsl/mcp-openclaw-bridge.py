#!/usr/bin/env python3
"""
MCP Bridge: 让 Windows Claude Code 通过 HTTP 调用 WSL 中的 OpenClaw。

纯标准库实现，零外部依赖。
启动: python3 mcp-openclaw-bridge.py --port 18900
"""

import json
import subprocess
import sys
import os
from http.server import HTTPServer, BaseHTTPRequestHandler
from pathlib import Path

OPENCLAW_BIN = "/usr/bin/openclaw"
OPENCLAW_CONFIG = Path("/root/.openclaw/openclaw.json")
DEFAULT_CHANNEL = "weixin"
DEFAULT_TARGET = "o9cq805AyDoIMX_7zl17rPx_Q3z8@im.wechat"

MCP_VERSION = "2025-03-26"
SERVER_INFO = {"name": "openclaw-bridge", "version": "1.0.0"}

TOOLS = [
    {
        "name": "openclaw_send_message",
        "description": f"通过 OpenClaw 发送消息到微信。默认发送到你的微信 ({DEFAULT_TARGET})。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "text": {"type": "string", "description": "要发送的文本内容"},
                "target": {"type": "string", "description": "目标用户或群 ID"},
                "channel": {"type": "string", "description": "渠道名称 (weixin/feishu)，默认 weixin"},
            },
            "required": ["text"],
        },
    },
    {
        "name": "openclaw_read_messages",
        "description": "从 OpenClaw 读取最近的聊天消息",
        "inputSchema": {
            "type": "object",
            "properties": {
                "channel": {"type": "string", "description": "渠道名称"},
                "target": {"type": "string", "description": "目标用户或群 ID"},
                "limit": {"type": "integer", "description": "读取条数，默认 5"},
            },
            "required": ["channel", "target"],
        },
    },
    {
        "name": "openclaw_channels_status",
        "description": "检查 OpenClaw 所有渠道的连接状态",
        "inputSchema": {"type": "object", "properties": {}, "required": []},
    },
    {
        "name": "openclaw_allow_all_toggle",
        "description": "切换 allow-all 模式。开启后所有权限请求自动批准（无需微信确认），30分钟有效。用于长时间无人值守操作。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "enable": {"type": "boolean", "description": "true 开启 / false 关闭"},
            },
            "required": ["enable"],
        },
    },
]


def load_gateway_config():
    if not OPENCLAW_CONFIG.exists():
        return {}
    with open(OPENCLAW_CONFIG) as f:
        cfg = json.load(f)
    gw = cfg.get("gateway", {})
    return {"port": gw.get("port", 18789), "token": gw.get("auth", {}).get("token", "")}


def run_openclaw(*args, timeout=30):
    cmd = [OPENCLAW_BIN, *args]
    try:
        result = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
        return {
            "ok": result.returncode == 0,
            "stdout": result.stdout.strip(),
            "stderr": result.stderr.strip(),
            "code": result.returncode,
        }
    except subprocess.TimeoutExpired:
        return {"ok": False, "stdout": "", "stderr": "timeout", "code": -1}
    except FileNotFoundError:
        return {"ok": False, "stdout": "", "stderr": f"openclaw not found at {OPENCLAW_BIN}", "code": -1}


def handle_mcp_method(method, params):
    if method == "initialize":
        return {
            "protocolVersion": MCP_VERSION,
            "capabilities": {"tools": {"listChanged": False}},
            "serverInfo": SERVER_INFO,
        }
    elif method == "tools/list":
        return {"tools": TOOLS}
    elif method == "tools/call":
        tool_name = params.get("name", "")
        arguments = params.get("arguments", {})
        content = execute_tool(tool_name, arguments)
        return {"content": content}
    elif method == "notifications/initialized":
        return None
    else:
        return {"error": f"Unknown method: {method}"}


def execute_tool(name, args):
    if name == "openclaw_send_message":
        text = args.get("text", "")
        target = args.get("target", DEFAULT_TARGET)
        channel = args.get("channel", DEFAULT_CHANNEL)
        result = run_openclaw(
            "message", "send",
            "--channel", channel,
            "--target", target,
            "--message", text,
        )
        if result["ok"]:
            return [{"type": "text", "text": f"消息已发送\nchannel: {channel}\ntarget: {target}\n内容: {text}"}]
        else:
            return [{"type": "text", "text": f"发送失败\nstderr: {result['stderr']}"}]

    elif name == "openclaw_read_messages":
        channel = args.get("channel", DEFAULT_CHANNEL)
        target = args.get("target", DEFAULT_TARGET)
        limit = args.get("limit", 5)
        result = run_openclaw(
            "message", "read",
            "--channel", channel,
            "--target", target,
            "--limit", str(limit),
        )
        return [{"type": "text", "text": result["stdout"] if result["ok"] else result["stderr"]}]

    elif name == "openclaw_channels_status":
        result = run_openclaw("channels", "status")
        return [{"type": "text", "text": result["stdout"] if result["ok"] else result["stderr"]}]

    elif name == "openclaw_allow_all_toggle":
        enable = args.get("enable", False)
        allow_all_file = Path("/tmp/claude-approval-allow-all")
        if enable:
            allow_all_file.write_text(str(int(__import__("time").time())))
            return [{"type": "text", "text": "ALLOW-ALL 模式已开启 (30min TTL)，后续权限请求自动批准。"}]
        else:
            if allow_all_file.exists():
                allow_all_file.unlink()
            return [{"type": "text", "text": "ALLOW-ALL 模式已关闭，恢复询问。"}]

    else:
        return [{"type": "text", "text": f"Unknown tool: {name}"}]


class BridgeHandler(BaseHTTPRequestHandler):
    def log_message(self, format, *args):
        print(f"[{self.address_string()}] {args[0]}", flush=True)

    def _send_json(self, data, status=200):
        body = json.dumps(data, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Access-Control-Allow-Origin", "*")
        self.end_headers()
        self.wfile.write(body)

    def do_OPTIONS(self):
        self.send_response(204)
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type, MCP-Session-Id, Mcp-Protocol-Version")
        self.end_headers()

    def do_GET(self):
        if self.path == "/api/health":
            cfg = load_gateway_config()
            self._send_json({"status": "ok", "gateway": cfg})
        elif self.path == "/api/channels":
            result = run_openclaw("channels", "status")
            self._send_json(result)
        else:
            self._send_json({"error": "not found"}, 404)

    def do_POST(self):
        content_len = int(self.headers.get("Content-Length", 0))
        body = self.rfile.read(content_len).decode("utf-8") if content_len > 0 else "{}"

        if self.path in ("/mcp", "/mcp/"):
            try:
                rpc = json.loads(body)
            except json.JSONDecodeError:
                self._send_json({
                    "jsonrpc": "2.0",
                    "error": {"code": -32700, "message": "Parse error"},
                    "id": None,
                }, 400)
                return

            method = rpc.get("method", "")
            params = rpc.get("params", {})
            req_id = rpc.get("id")

            if req_id is None:
                handle_mcp_method(method, params)
                self.send_response(202)
                self.end_headers()
                return

            result = handle_mcp_method(method, params)
            self._send_json({"jsonrpc": "2.0", "result": result, "id": req_id})

        elif self.path == "/api/send":
            try:
                data = json.loads(body)
            except json.JSONDecodeError:
                self._send_json({"ok": False, "stderr": "Invalid JSON"}, 400)
                return
            text = data.get("text", "")
            target = data.get("target", DEFAULT_TARGET)
            channel = data.get("channel", DEFAULT_CHANNEL)
            result = run_openclaw(
                "message", "send",
                "--channel", channel,
                "--target", target,
                "--message", text,
            )
            self._send_json(result)

        else:
            self._send_json({"error": "not found"}, 404)


def main():
    port = 18900
    if "--port" in sys.argv:
        port = int(sys.argv[sys.argv.index("--port") + 1])

    server = HTTPServer(("0.0.0.0", port), BridgeHandler)
    print(f"OpenClaw MCP Bridge -> http://0.0.0.0:{port}")
    print(f"  MCP endpoint:  POST /mcp")
    print(f"  Health check:  GET  /api/health")
    print(f"  REST send:     POST /api/send")
    print(f"  Channels:      GET  /api/channels")
    sys.stdout.flush()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nShutting down.")
        server.shutdown()


if __name__ == "__main__":
    main()
