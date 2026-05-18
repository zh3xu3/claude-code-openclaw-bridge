#!/usr/bin/env python3
"""
OpenClaw 审批监听器 — 监控微信会话 JSONL，检测 y/n/a 回复。

支持三种回复:
  y / yes / 批准 / allow     — 批准当前请求
  n / no  / 拒绝 / deny      — 拒绝当前请求
  a / all / 全部             — 批准当前请求 + 开启 allow-all 模式（后续请求自动放行）

allow-all 标记文件: /tmp/claude-approval-allow-all (30min TTL)
"""

import json
import os
import re
import sys
import time
from pathlib import Path

SESSIONS_DIR = Path(os.path.expanduser("~/.openclaw/agents/main/sessions"))
RESPONSE_DIR = Path("/tmp/claude-approval-response")
SESSIONS_JSON = SESSIONS_DIR / "sessions.json"
ALLOW_ALL_FILE = Path("/tmp/claude-approval-allow-all")
ALLOW_ALL_TTL = 1800  # 30 minutes
CURSOR_FILE = Path("/tmp/claude-approval-cursor.json")

APPROVE_WORDS = {"y", "yes", "批准", "allow", "ok", "允许", "同意", "确认"}
DENY_WORDS = {"n", "no", "拒绝", "deny", "denied", "禁止", "不"}
ALLOW_ALL_WORDS = {"a", "all", "全部", "全部批准", "始终允许", "allowall"}


def load_cursor() -> dict:
    if CURSOR_FILE.exists():
        try:
            return json.loads(CURSOR_FILE.read_text())
        except (json.JSONDecodeError, OSError):
            pass
    return {}


def save_cursor(cursor: dict):
    CURSOR_FILE.parent.mkdir(parents=True, exist_ok=True)
    CURSOR_FILE.write_text(json.dumps(cursor))


def find_wechat_session() -> str | None:
    if not SESSIONS_JSON.exists():
        return None
    try:
        sessions = json.loads(SESSIONS_JSON.read_text())
        for key, info in sessions.items():
            if "weixin" in key.lower() and info.get("chatType") == "direct":
                return info.get("sessionFile")
    except (json.JSONDecodeError, OSError):
        pass
    return None


def find_pending_requests() -> dict[str, int]:
    pending = {}
    if not RESPONSE_DIR.exists():
        return pending
    for f in RESPONSE_DIR.iterdir():
        if f.name.endswith(".pending"):
            req_id = f.name.replace(".pending", "")
            try:
                data = json.loads(f.read_text())
                pending[req_id] = data.get("ts", 0)
            except (json.JSONDecodeError, OSError):
                pass
    return pending


def set_allow_all():
    """启用 allow-all 模式（写入时间戳标记文件）。"""
    ALLOW_ALL_FILE.write_text(str(int(time.time())))
    print("[approval_watcher] ALLOW-ALL 模式已开启 (30min TTL)", flush=True)


def is_allow_all_active() -> bool:
    """检查 allow-all 是否在有效期内。"""
    if not ALLOW_ALL_FILE.exists():
        return False
    try:
        ts = int(ALLOW_ALL_FILE.read_text().strip())
        return (time.time() - ts) < ALLOW_ALL_TTL
    except (ValueError, OSError):
        return False


def process_new_lines(session_file: str, last_line: int) -> int:
    try:
        with open(session_file, "r") as f:
            lines = f.readlines()
    except OSError:
        return last_line

    if len(lines) <= last_line:
        return last_line

    pending = find_pending_requests()
    new_lines = lines[last_line:]

    for line in new_lines:
        line = line.strip()
        if not line:
            continue
        try:
            entry = json.loads(line)
        except json.JSONDecodeError:
            continue

        if entry.get("role") != "user":
            continue

        content = str(entry.get("content", "")).strip().lower()
        if not content:
            continue

        # 匹配 <id>:<action> 格式
        req_match = re.match(r"([a-f0-9]{6,8}):\s*(y|n|a)", content)
        if req_match:
            req_id = req_match.group(1)
            action = req_match.group(2)
            if action == "y":
                write_response(req_id, "approved")
            elif action == "n":
                write_response(req_id, "denied")
            elif action == "a":
                write_response(req_id, "approved")
                set_allow_all()
            (RESPONSE_DIR / f"{req_id}.pending").unlink(missing_ok=True)
            continue

        # 全局 allow-all 回复
        if content in ALLOW_ALL_WORDS:
            set_allow_all()
            # 同时批准最近一次 pending
            if pending:
                newest = max(pending.items(), key=lambda x: x[1])
                write_response(newest[0], "approved")
                (RESPONSE_DIR / f"{newest[0]}.pending").unlink(missing_ok=True)
                pending.pop(newest[0], None)
            continue

        # y / n 匹配
        if content in APPROVE_WORDS:
            if pending:
                newest = max(pending.items(), key=lambda x: x[1])
                write_response(newest[0], "approved")
                (RESPONSE_DIR / f"{newest[0]}.pending").unlink(missing_ok=True)
            continue

        if content in DENY_WORDS:
            if pending:
                newest = max(pending.items(), key=lambda x: x[1])
                write_response(newest[0], "denied")
                (RESPONSE_DIR / f"{newest[0]}.pending").unlink(missing_ok=True)
            continue

    return len(lines)


def write_response(req_id: str, result: str):
    RESPONSE_DIR.mkdir(parents=True, exist_ok=True)
    (RESPONSE_DIR / req_id).write_text(result)
    ts = time.strftime("%H:%M:%S")
    print(f"[{ts}] {req_id} -> {result}", flush=True)


def main():
    print("[approval_watcher] 启动, 监控 OpenClaw WeChat 会话...", flush=True)
    cursor = load_cursor()

    while True:
        session_file = find_wechat_session()
        if session_file:
            last_line = cursor.get(session_file, 0)
            new_last = process_new_lines(session_file, last_line)
            if new_last != last_line:
                cursor[session_file] = new_last
                save_cursor(cursor)
        time.sleep(2)


if __name__ == "__main__":
    main()
