#!/usr/bin/env python3
"""
MCP Config Doctor Lite v1.1.0 - minimal read-only JSON-RPC 2.0 stdio MCP server.

Pure Python 3.9+ standard library. Zero network calls, never executes configured servers,
zero file writes. All diagnostic logging goes strictly to stderr; stdout carries
only single-line JSON-RPC 2.0 messages.

Exposed tools (2, read-only):
  - mcp_doctor_scan       locate documented MCP configs & context files (+ chars/4 estimate)
  - mcp_doctor_lint_json  static lint of an mcpServers JSON config (JSON only)
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from typing import Any

# Ensure sibling import works even under `python3 -I`
_HERE = os.path.dirname(os.path.abspath(__file__))
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)

import mcpdoctor_lite as lite  # noqa: E402

SERVER_NAME = "mcp-config-doctor-lite"
SERVER_VERSION = "1.1.0"
DEFAULT_PROTOCOL_VERSION = "2024-11-05"
SUPPORTED_PROTOCOL_VERSIONS = ("2025-03-26", "2024-11-05")
MAX_INPUT_BYTES = 2 * 1024 * 1024

TOOLS: list[dict[str, Any]] = [
    {
        "name": "mcp_doctor_scan",
        "description": (
            "Read-only scan of a project directory for documented MCP config files "
            "(Claude Code, Cursor, Codex, Windsurf; Antigravity location is unverified "
            "and not auto-detected) plus context files (CLAUDE.md, AGENTS.md, .cursorrules, "
            "GEMINI.md) with rough ceil(chars/4) token estimates."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "project_dir": {
                    "type": "string",
                    "description": "Path to the project directory to scan.",
                },
                "include_user_level": {
                    "type": "boolean",
                    "default": False,
                    "description": "When true, also inspect documented user-level config paths.",
                },
            },
            "required": ["project_dir"],
            "additionalProperties": False,
        },
        "annotations": {
            "readOnlyHint": True,
            "destructiveHint": False,
            "idempotentHint": True,
            "openWorldHint": False,
        },
    },
    {
        "name": "mcp_doctor_lint_json",
        "description": (
            "Read-only static lint of an mcpServers JSON config (invalid JSON, duplicate "
            "server keys, missing command/url, missing executables on PATH, missing absolute "
            "or relative paths in args, empty env values). JSON only; no TOML or secret scan."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "config_text": {
                    "type": "string",
                    "description": "Raw JSON text containing an mcpServers object.",
                },
                "config_path": {
                    "type": "string",
                    "description": "Path to a local JSON mcpServers config file.",
                },
                "base_dir": {
                    "type": "string",
                    "description": "Optional base directory for resolving relative paths in args.",
                },
            },
            "additionalProperties": False,
        },
        "annotations": {
            "readOnlyHint": True,
            "destructiveHint": False,
            "idempotentHint": True,
            "openWorldHint": False,
        },
    },
]


def _log(msg: str) -> None:
    sys.stderr.write(f"[{SERVER_NAME}] {msg}\n")
    sys.stderr.flush()


def _send(payload: dict[str, Any]) -> None:
    sys.stdout.write(json.dumps(payload, separators=(",", ":")) + "\n")
    sys.stdout.flush()


def _rpc_result(req_id: Any, result: dict[str, Any]) -> dict[str, Any]:
    return {"jsonrpc": "2.0", "id": req_id, "result": result}


def _rpc_error(req_id: Any, code: int, message: str) -> dict[str, Any]:
    return {"jsonrpc": "2.0", "id": req_id, "error": {"code": code, "message": message}}


def _tool_response(payload: dict[str, Any], is_error: bool = False) -> dict[str, Any]:
    return {
        "content": [{"type": "text", "text": json.dumps(payload, indent=2)}],
        "isError": bool(is_error),
    }


def _call_scan(args: dict[str, Any]) -> dict[str, Any]:
    extra = set(args.keys()) - {"project_dir", "include_user_level"}
    if extra:
        return _tool_response({"ok": False, "error": f"Unknown argument(s): {sorted(extra)}"}, is_error=True)
    proj = args.get("project_dir")
    if not isinstance(proj, str) or not proj.strip():
        return _tool_response({"ok": False, "error": "`project_dir` must be a non-empty string."}, is_error=True)
    inc_user = args.get("include_user_level", False)
    if not isinstance(inc_user, bool):
        return _tool_response({"ok": False, "error": "`include_user_level` must be a boolean."}, is_error=True)
    ns = argparse.Namespace(project_dir=proj, include_user_level=inc_user)
    res, rc = lite.cmd_scan(ns)
    return _tool_response(res, is_error=(rc != 0))


def _call_lint_json(args: dict[str, Any]) -> dict[str, Any]:
    extra = set(args.keys()) - {"config_text", "config_path", "base_dir"}
    if extra:
        return _tool_response({"ok": False, "error": f"Unknown argument(s): {sorted(extra)}"}, is_error=True)
    cfg_text = args.get("config_text")
    cfg_path = args.get("config_path")
    base_dir = args.get("base_dir")
    if base_dir is not None and not isinstance(base_dir, str):
        return _tool_response({"ok": False, "error": "`base_dir` must be a string."}, is_error=True)
    if (cfg_text is None) == (cfg_path is None):
        return _tool_response(
            {"ok": False, "error": "Provide exactly one of `config_text` or `config_path`."},
            is_error=True,
        )
    if cfg_path is not None:
        if not isinstance(cfg_path, str) or not cfg_path.strip():
            return _tool_response({"ok": False, "error": "`config_path` must be a non-empty string."}, is_error=True)
        expanded = os.path.expanduser(cfg_path)
        if not os.path.isfile(expanded):
            return _tool_response({"ok": False, "error": f"File not found: {cfg_path}"}, is_error=True)
        if expanded.lower().endswith(".toml"):
            return _tool_response({"ok": False, "error": "Lite lints JSON `mcpServers` configs only."}, is_error=True)
        text = lite._read(expanded)
        label = os.path.basename(expanded)
        resolved_base = base_dir or os.path.dirname(os.path.abspath(expanded))
    else:
        if not isinstance(cfg_text, str):
            return _tool_response({"ok": False, "error": "`config_text` must be a string."}, is_error=True)
        if len(cfg_text.encode("utf-8")) > MAX_INPUT_BYTES:
            return _tool_response({"ok": False, "error": "config_text exceeds 2 MB limit."}, is_error=True)
        text = cfg_text
        label = "inline.json"
        resolved_base = base_dir or os.getcwd()
    findings = lite.lint_config_text(text, label, resolved_base)
    err_count = sum(1 for f in findings if f["severity"] == "error")
    warn_count = sum(1 for f in findings if f["severity"] == "warn")
    return _tool_response(
        {"ok": True, "file": label, "error_count": err_count, "warn_count": warn_count, "findings": findings},
        is_error=False,
    )


def handle_message(msg: Any) -> dict[str, Any] | None:
    if not isinstance(msg, dict) or msg.get("jsonrpc") != "2.0" or "method" not in msg:
        return _rpc_error(msg.get("id") if isinstance(msg, dict) else None, -32600, "Invalid Request")
    method = msg.get("method")
    if not isinstance(method, str):
        return _rpc_error(msg.get("id"), -32600, "Invalid Request: method must be a string")
    is_notification = "id" not in msg
    req_id = msg.get("id")
    params = msg.get("params")
    if params is None:
        params = {}
    if not isinstance(params, dict):
        return None if is_notification else _rpc_error(req_id, -32602, "Invalid params: expected object")

    if method == "notifications/initialized" or (is_notification and method.startswith("notifications/")):
        return None
    if is_notification:
        return None

    if method == "initialize":
        req_ver = params.get("protocolVersion")
        proto = req_ver if req_ver in SUPPORTED_PROTOCOL_VERSIONS else DEFAULT_PROTOCOL_VERSION
        return _rpc_result(
            req_id,
            {
                "protocolVersion": proto,
                "capabilities": {"tools": {}},
                "serverInfo": {"name": SERVER_NAME, "version": SERVER_VERSION},
            },
        )
    if method == "ping":
        return _rpc_result(req_id, {})
    if method == "tools/list":
        return _rpc_result(req_id, {"tools": TOOLS})
    if method == "tools/call":
        name = params.get("name")
        arguments = params.get("arguments") or {}
        if not isinstance(arguments, dict):
            return _rpc_error(req_id, -32602, "Invalid params: arguments must be an object")
        try:
            if name == "mcp_doctor_scan":
                return _rpc_result(req_id, _call_scan(arguments))
            if name == "mcp_doctor_lint_json":
                return _rpc_result(req_id, _call_lint_json(arguments))
            return _rpc_error(req_id, -32601, f"Unknown tool: {name}")
        except Exception as exc:  # noqa: BLE001
            _log(f"tool error ({name}): {type(exc).__name__}: {exc}")
            return _rpc_result(req_id, _tool_response({"ok": False, "error": f"{type(exc).__name__}: {exc}"}, is_error=True))
    return _rpc_error(req_id, -32601, f"Method not found: {method}")


def serve() -> int:
    _log(f"starting {SERVER_VERSION} on stdio (2 read-only tools)")
    for raw_line in sys.stdin:
        line = raw_line.strip()
        if not line:
            continue
        try:
            msg = json.loads(line)
        except json.JSONDecodeError as exc:
            _log(f"parse error: {exc.msg}")
            _send(_rpc_error(None, -32700, f"Parse error: {exc.msg}"))
            continue
        reply = handle_message(msg)
        if reply is not None:
            _send(reply)
    _log("stdin closed, exiting")
    return 0


if __name__ == "__main__":
    sys.exit(serve())
