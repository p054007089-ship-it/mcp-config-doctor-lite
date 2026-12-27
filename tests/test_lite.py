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
            self.assertNotIn(banned, src, f"Pro-only marker `{banned}` found in Lite")
        self.assertEqual({p.name for p in ROOT.glob("*.py")}, {"mcpdoctor_lite.py"})


if __name__ == "__main__":
    unittest.main()
