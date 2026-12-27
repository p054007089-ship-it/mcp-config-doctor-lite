#!/usr/bin/env python3
"""Tests for MCP Config Doctor Lite. Run: python3 -I -m unittest discover -s tests"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LITE = ROOT / "mcpdoctor_lite.py"
sys.path.insert(0, str(ROOT))
import mcpdoctor_lite as lite  # noqa: E402


def run(*a):
    p = subprocess.run([sys.executable, "-I", str(LITE), *a], capture_output=True, text=True)
    return p.returncode, p.stdout


class TestLite(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._td = tempfile.TemporaryDirectory()
        b = Path(cls._td.name) / "proj"
        (b / ".cursor").mkdir(parents=True)
        cls.base = b
        (b / ".mcp.json").write_text(
            '{"mcpServers": {\n'
            ' "a": {"command": "no-such-binary-zzz"},\n'
            ' "a": {"command": "python3", "args": ["/no/such/path.py"]},\n'
            ' "b": {"command": "python3 server.py"},\n'
            ' "c": {"command": "%s", "env": {"X": ""}},\n'
            ' "d": {"args": []}\n'
            "}}\n" % sys.executable.replace("\\", "\\\\"), encoding="utf-8")
        (b / ".cursor" / "mcp.json").write_text(json.dumps({"mcpServers": {"ok": {"command": sys.executable, "args": ["-m", "http.server"]}}}), encoding="utf-8")
        (b / "AGENTS.md").write_text("x" * 40000, encoding="utf-8")
        (b / "CLAUDE.md").write_text("short\n", encoding="utf-8")

    @classmethod
    def tearDownClass(cls):
        cls._td.cleanup()

    def test_scan(self):
        rc, out = run("--json", "scan", str(self.base))
        d = json.loads(out)
        self.assertEqual(rc, 0)
        self.assertEqual({c["client"] for c in d["config_files"]}, {"Claude Code", "Cursor"})
        self.assertEqual([c for c in d["config_files"] if c["client"] == "Cursor"][0]["server_count"], 1)
        self.assertEqual(sorted(c["file"] for c in d["context_files"]), ["AGENTS.md", "CLAUDE.md"])

    def test_lint_config(self):
        rc, out = run("--json", "lint-config", str(self.base / ".mcp.json"))
        d = json.loads(out)
        self.assertEqual(rc, 1)
        codes = {f["code"] for f in d["findings"]}
        for want in ("DUPLICATE_SERVER_NAME", "ARG_PATH_MISSING", "COMMAND_CONTAINS_ARGS", "ENV_EMPTY_VALUE", "MISSING_COMMAND_OR_URL"):
            self.assertIn(want, codes)
        rc, out = run("--json", "lint-config", str(self.base / ".cursor" / "mcp.json"))
        self.assertEqual(rc, 0)
        rc, out = run("--json", "lint-config", str(self.base / "nope.json"))
        self.assertEqual(rc, 2)

    def test_invalid_json(self):
        fs = lite.lint_config_text('{"mcpServers": {"a": {},}}', "x.json", ".")
        self.assertEqual(fs[0]["code"], "INVALID_JSON")

    def test_estimate_is_chars_div_4_and_labelled(self):
        rc, out = run("--json", "estimate-context", str(self.base))
        d = json.loads(out)
        agents = [r for r in d["files"] if r["file"] == "AGENTS.md"][0]
        self.assertEqual(agents["estimated_tokens"], 10000)
        self.assertIn("ESTIMATE", d["token_note"])
        self.assertIn("LARGE_CONTEXT_FILE", {f["code"] for f in d["findings"]})
        self.assertEqual(rc, 0)

    def test_human_output_labels_estimate(self):
        rc, out = run("estimate-context", str(self.base))
        self.assertIn("(estimate)", out)

    def test_no_pro_leakage(self):
        src = LITE.read_text(encoding="utf-8")
        for banned in ("handshake", "Popen", "subprocess", "schema_lint", "tools/list", "jsonrpc", "SECRET_PATTERNS", "mask_secret",
                       "config_convert", "generate_agents", "POSSIBLE_CONTRADICTION", "ghp_", "AKIA", "tomllib", "initialize"):
            self.assertNotIn(banned, src, f"Pro-only marker `{banned}` found in Lite CLI")
        srv_src = (ROOT / "mcp_doctor_lite_server.py").read_text(encoding="utf-8")
        for banned in ("handshake", "Popen", "subprocess", "schema_lint", "SECRET_PATTERNS", "mask_secret",
                       "config_convert", "generate_agents", "POSSIBLE_CONTRADICTION", "ghp_", "AKIA", "tomllib",
                       "allow-exec", "allow_exec", "sk-", "BEGIN PRIVATE KEY"):
            self.assertNotIn(banned, srv_src, f"Pro-only marker `{banned}` found in Lite MCP server")
        self.assertEqual({p.name for p in ROOT.glob("*.py")}, {"mcpdoctor_lite.py", "mcp_doctor_lite_server.py"})

    def test_stdio_mcp_server_lifecycle_and_two_tools(self):
        srv_path = ROOT / "mcp_doctor_lite_server.py"
        requests = [
            {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2024-11-05", "capabilities": {}, "clientInfo": {"name": "unittest", "version": "1.0"}}},
            {"jsonrpc": "2.0", "method": "notifications/initialized"},
            {"jsonrpc": "2.0", "id": 2, "method": "ping"},
            {"jsonrpc": "2.0", "id": 3, "method": "tools/list"},
            {"jsonrpc": "2.0", "id": 4, "method": "tools/call", "params": {"name": "mcp_doctor_scan", "arguments": {"project_dir": str(self.base)}}},
            {"jsonrpc": "2.0", "id": 5, "method": "tools/call", "params": {"name": "mcp_doctor_lint_json", "arguments": {"config_text": '{"mcpServers":{"x":{"command":"no-such-binary-zzz"}}}'}}},
            {"jsonrpc": "2.0", "id": 6, "method": "tools/call", "params": {"name": "mcp_doctor_lint_json", "arguments": {"config_path": str(self.base / ".cursor" / "mcp.json")}}},
            {"jsonrpc": "2.0", "id": 7, "method": "tools/call", "params": {"name": "mcp_doctor_lint_json", "arguments": {"config_path": str(self.base / "codex.toml")}}},
            {"jsonrpc": "2.0", "id": 8, "method": "tools/call", "params": {"name": "mcp_doctor_secret_scan", "arguments": {}}},
        ]
        # Create a dummy .toml file so the TOML rejection branch is explicitly hit
        toml_p = self.base / "codex.toml"
        toml_p.write_text("[mcp_servers.a]\ncommand = 'python3'\n", encoding="utf-8")
        try:
            payload = "\n".join(json.dumps(r) for r in requests) + "\n{broken json\n"
            proc = subprocess.run(
                [sys.executable, "-I", "-B", str(srv_path)],
                input=payload,
                capture_output=True,
                text=True,
                timeout=10,
            )
            self.assertEqual(proc.returncode, 0, proc.stderr)
            # stdout must contain ONLY valid JSON-RPC 2.0 lines (zero diagnostic noise!)
            lines = [ln for ln in proc.stdout.splitlines() if ln.strip()]
            self.assertEqual(len(lines), 9, f"Expected 9 replies (no reply for notification), got {len(lines)}: {lines}")
            replies = [json.loads(ln) for ln in lines]
            self.assertTrue(all(r.get("jsonrpc") == "2.0" for r in replies))
            # stderr receives startup log cleanly
            self.assertIn("mcp-config-doctor-lite", proc.stderr)

            by_id = {r["id"]: r for r in replies if r.get("id") is not None}
            self.assertEqual(by_id[1]["result"]["serverInfo"]["name"], "mcp-config-doctor-lite")
            self.assertEqual(by_id[1]["result"]["protocolVersion"], "2024-11-05")
            self.assertEqual(by_id[2]["result"], {})

            tools = by_id[3]["result"]["tools"]
            self.assertEqual([t["name"] for t in tools], ["mcp_doctor_scan", "mcp_doctor_lint_json"])
            self.assertTrue(all(t["annotations"]["readOnlyHint"] is True for t in tools))

            scan_res = json.loads(by_id[4]["result"]["content"][0]["text"])
            self.assertTrue(scan_res["ok"])
            self.assertEqual({c["client"] for c in scan_res["config_files"]}, {"Claude Code", "Cursor"})
            self.assertFalse(by_id[4]["result"]["isError"])

            lint_bad = json.loads(by_id[5]["result"]["content"][0]["text"])
            self.assertTrue(lint_bad["ok"])
            self.assertEqual(lint_bad["error_count"], 1)
            self.assertEqual(lint_bad["findings"][0]["code"], "COMMAND_NOT_FOUND")
            self.assertFalse(by_id[5]["result"]["isError"])

            lint_ok = json.loads(by_id[6]["result"]["content"][0]["text"])
            self.assertTrue(lint_ok["ok"])
            self.assertEqual(lint_ok["error_count"], 0)

            self.assertTrue(by_id[7]["result"]["isError"])
            self.assertIn("JSON", by_id[7]["result"]["content"][0]["text"])

            self.assertEqual(by_id[8]["error"]["code"], -32601)
            parse_errs = [r for r in replies if r.get("id") is None]
            self.assertEqual(parse_errs[0]["error"]["code"], -32700)
        finally:
            toml_p.unlink(missing_ok=True)


if __name__ == "__main__":
    unittest.main()
