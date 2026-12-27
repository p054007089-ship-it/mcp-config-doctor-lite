#!/usr/bin/env python3
"""
MCP Config Doctor Lite (MIT) - free, read-only, zero-dependency CLI (Python 3.9+ standard library).

Commands:
  scan              find MCP config files + AI context files (CLAUDE.md, AGENTS.md, ...) in a project
  lint-config       basic lint of an MCP `mcpServers` JSON config
  estimate-context  size + ESTIMATED token count (characters / 4) of context files

Exit codes: 0 = clean, 1 = lint errors found, 2 = usage / input error.
Honest scope: static checks written to each tool's documented config format and verified by unit tests;
not live-tested inside each IDE. Token numbers are estimates, not vendor tokenizer counts.
"""

from __future__ import annotations

import argparse
import json
import math
import os
import re
import shutil
import sys
from typing import Any

VERSION = "1.0.0"

CONFIG_LOCATIONS = [
    ("Claude Code", ".mcp.json", "~/.claude.json"),
    ("Cursor", ".cursor/mcp.json", "~/.cursor/mcp.json"),
    ("Codex", ".codex/config.toml", "~/.codex/config.toml"),
    ("Windsurf", None, "~/.codeium/windsurf/mcp_config.json"),
]
CONTEXT_FILENAMES = ["CLAUDE.md", "AGENTS.md", ".cursorrules", "GEMINI.md"]
SKIP_DIRS = {"node_modules", ".git", ".venv", "venv", "__pycache__", "dist", "build", ".next", "target"}
WIN_DRIVE = re.compile(r"^[A-Za-z]:[\\/]")


def est_tokens(text: str) -> int:
    return int(math.ceil(len(text) / 4.0))


def _read(path: str) -> str:
    with open(os.path.expanduser(path), "rb") as fh:
        return fh.read(2 * 1024 * 1024).decode("utf-8", errors="replace")


def _finding(sev: str, code: str, msg: str, **extra: Any) -> dict[str, Any]:
    d = {"severity": sev, "code": code, "message": msg}
    d.update({k: v for k, v in extra.items() if v is not None})
    return d


class _Obj(dict):
    dup_keys: list[str]


def _hook(pairs: list[tuple[str, Any]]) -> "_Obj":
    o = _Obj()
    o.dup_keys = []
    for k, v in pairs:
        if k in o:
            o.dup_keys.append(k)
        o[k] = v
    return o


def lint_config_text(text: str, label: str, base_dir: str) -> list[dict[str, Any]]:
    fs: list[dict[str, Any]] = []
    try:
        doc = json.loads(text, object_pairs_hook=_hook)
    except json.JSONDecodeError as exc:
        return [_finding("error", "INVALID_JSON", f"JSON parse error: {exc.msg} (strict JSON: no comments, no trailing commas).", file=label, line=exc.lineno)]
    if not isinstance(doc, dict) or "mcpServers" not in doc:
        return [_finding("error", "NO_MCPSERVERS_KEY", "No top-level `mcpServers` object found.", file=label)]
    block = doc["mcpServers"]
    if not isinstance(block, dict):
        return [_finding("error", "NO_MCPSERVERS_KEY", "`mcpServers` must be an object.", file=label)]
    for d in getattr(block, "dup_keys", []):
        fs.append(_finding("error", "DUPLICATE_SERVER_NAME", f"Server name `{d}` appears more than once; JSON parsers keep only the last one.", file=label, server=d))
    if not block:
        fs.append(_finding("warn", "EMPTY_MCPSERVERS", "`mcpServers` is empty.", file=label))
    for name, entry in block.items():
        ctx = {"file": label, "server": name}
        if not isinstance(entry, dict):
            fs.append(_finding("error", "SERVER_NOT_OBJECT", "Server entry must be an object.", **ctx))
            continue
        cmd = entry.get("command")
        url = entry.get("url", entry.get("serverUrl"))
        if cmd is None and url is None:
            fs.append(_finding("error", "MISSING_COMMAND_OR_URL", "Server has neither `command` nor `url`.", **ctx))
        if isinstance(cmd, str) and cmd.strip():
            if re.search(r"\s", cmd.strip()) and "args" not in entry and not os.path.exists(os.path.expanduser(cmd)):
                fs.append(_finding("warn", "COMMAND_CONTAINS_ARGS", "`command` contains spaces but there is no `args`; split the executable from its arguments.", **ctx))
            c = os.path.expanduser(cmd.strip())
            if os.sep in c or WIN_DRIVE.match(c):
                p = c if os.path.isabs(c) else os.path.join(base_dir, c)
                if not os.path.exists(p):
                    fs.append(_finding("error", "COMMAND_NOT_FOUND", f"`{cmd}` does not exist on this machine.", **ctx))
            elif shutil.which(c) is None:
                fs.append(_finding("error", "COMMAND_NOT_FOUND", f"`{cmd}` was not found on PATH.", **ctx))
        elif cmd is not None:
            fs.append(_finding("error", "COMMAND_NOT_STRING", "`command` must be a non-empty string.", **ctx))
        args = entry.get("args", [])
        if not isinstance(args, list):
            fs.append(_finding("error", "ARGS_NOT_LIST", "`args` must be an array of strings.", **ctx))
            args = []
        for i, a in enumerate(args):
            if not isinstance(a, str):
                fs.append(_finding("error", "ARG_NOT_STRING", f"args[{i}] must be a string.", **ctx))
                continue
            v = a.split("=", 1)[1] if a.startswith("-") and "=" in a else a
            if v and not v.startswith("-") and "://" not in v and "$" not in v and (v.startswith(("/", "./", "../")) or WIN_DRIVE.match(v)):
                p = v if os.path.isabs(v) or WIN_DRIVE.match(v) else os.path.join(base_dir, v)
                if not os.path.exists(p):
                    fs.append(_finding("error", "ARG_PATH_MISSING", f"args[{i}] path does not exist: {v}", **ctx))
        env = entry.get("env")
        if env is not None and not isinstance(env, dict):
            fs.append(_finding("error", "ENV_NOT_OBJECT", "`env` must be an object.", **ctx))
        elif isinstance(env, dict):
            for k, v in env.items():
                if isinstance(v, str) and not v.strip():
                    fs.append(_finding("warn", "ENV_EMPTY_VALUE", f"env.{k} is empty.", **ctx))
    return fs


def _walk(root: str, names: list[str], depth: int = 3) -> list[str]:
    root = os.path.abspath(os.path.expanduser(root))
    out: list[str] = []
    base = root.rstrip(os.sep).count(os.sep)
    for dp, dn, fn in os.walk(root):
        d = dp.rstrip(os.sep).count(os.sep) - base
        dn[:] = sorted(x for x in dn if x not in SKIP_DIRS and (x in (".cursor", ".codex") or not x.startswith(".")))
        if d >= depth:
            dn[:] = []
        out.extend(os.path.join(dp, f) for f in sorted(fn) if f in names)
    return out[:200]


def cmd_scan(args: argparse.Namespace) -> tuple[dict[str, Any], int]:
    root = os.path.abspath(os.path.expanduser(args.project_dir))
    if not os.path.isdir(root):
        return {"ok": False, "error": f"Not a directory: {args.project_dir}"}, 2
    configs = []
    for client, proj, user in CONFIG_LOCATIONS:
        if proj and os.path.isfile(os.path.join(root, proj)):
            configs.append({"client": client, "scope": "project", "path": os.path.relpath(os.path.join(root, proj), root)})
        if args.include_user_level and os.path.isfile(os.path.expanduser(user)):
            configs.append({"client": client, "scope": "user", "path": user})
    for c in configs:
        p = c["path"] if c["scope"] == "user" else os.path.join(root, c["path"])
        p = os.path.expanduser(p)
        c["format"] = "toml" if p.endswith(".toml") else "json"
        if c["format"] == "json":
            try:
                d = json.loads(_read(p))
                c["server_count"] = len(d.get("mcpServers", {})) if isinstance(d, dict) and isinstance(d.get("mcpServers"), dict) else 0
            except Exception:  # noqa: BLE001
                c["server_count"] = None
    ctx = []
    for f in _walk(root, CONTEXT_FILENAMES):
        t = _read(f)
        ctx.append({"file": os.path.relpath(f, root), "chars": len(t), "estimated_tokens": est_tokens(t)})
    return {"ok": True, "project": os.path.basename(root), "config_files": configs, "context_files": ctx,
            "note": "Antigravity config location is unverified and is not auto-detected; pass it to lint-config explicitly."}, 0


def cmd_lint(args: argparse.Namespace) -> tuple[dict[str, Any], int]:
    p = os.path.expanduser(args.config)
    if not os.path.isfile(p):
        return {"ok": False, "error": f"File not found: {args.config}"}, 2
    if p.lower().endswith(".toml"):
        return {"ok": False, "error": "Lite lints JSON `mcpServers` configs only."}, 2
    fs = lint_config_text(_read(p), os.path.basename(p), args.base_dir or os.path.dirname(os.path.abspath(p)))
    ec = sum(1 for f in fs if f["severity"] == "error")
    wc = sum(1 for f in fs if f["severity"] == "warn")
    return {"ok": True, "error_count": ec, "warn_count": wc, "findings": fs}, (1 if ec else 0)


def cmd_estimate(args: argparse.Namespace) -> tuple[dict[str, Any], int]:
    files = [os.path.abspath(os.path.expanduser(f)) for f in args.file]
    if args.project_dir:
        if not os.path.isdir(os.path.expanduser(args.project_dir)):
            return {"ok": False, "error": f"Not a directory: {args.project_dir}"}, 2
        files += _walk(args.project_dir, CONTEXT_FILENAMES)
    if not files:
        return {"ok": False, "error": "Provide a project_dir or --file."}, 2
    rows, total, fs = [], 0, []
    for f in files:
        try:
            t = _read(f)
        except OSError as exc:
            fs.append(_finding("error", "CANNOT_READ_FILE", str(exc), file=os.path.basename(f)))
            continue
        n = est_tokens(t)
        total += n
        rows.append({"file": os.path.basename(f) if not args.project_dir else os.path.relpath(f, os.path.abspath(os.path.expanduser(args.project_dir))),
                     "chars": len(t), "lines": len(t.splitlines()), "estimated_tokens": n})
        if n > args.warn_tokens:
            fs.append(_finding("warn", "LARGE_CONTEXT_FILE", f"~{n} tokens (estimate) is above the {args.warn_tokens}-token review threshold (this tool's default, not a vendor limit).", file=rows[-1]["file"]))
    ec = sum(1 for f in fs if f["severity"] == "error")
    return {"ok": True, "files": rows, "total_estimated_tokens": total, "token_note": "ESTIMATE: ceil(characters / 4); not a vendor tokenizer count.",
            "error_count": ec, "warn_count": len(fs) - ec, "findings": fs}, (1 if ec else 0)


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(prog="mcpdoctor-lite", description="MCP Config Doctor Lite (MIT): read-only MCP config + AI context checks.")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--version", action="version", version=f"mcpdoctor-lite {VERSION}")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("scan", help="find MCP config + context files")
    p.add_argument("project_dir")
    p.add_argument("--include-user-level", action="store_true")
    p = sub.add_parser("lint-config", help="lint an mcpServers JSON config")
    p.add_argument("config")
    p.add_argument("--base-dir")
    p = sub.add_parser("estimate-context", help="ESTIMATE tokens of context files")
    p.add_argument("project_dir", nargs="?")
    p.add_argument("--file", action="append", default=[])
    p.add_argument("--warn-tokens", type=int, default=3000)
    return ap


def _human(res: dict[str, Any]) -> None:
    if not res.get("ok"):
        print("[FAIL] " + res.get("error", ""))
        return
    for c in res.get("config_files", []):
        print(f"config  {c['client']:<12} {c['scope']:<7} {c['path']}  servers={c.get('server_count', '?')}")
    for c in res.get("context_files", []):
        print(f"context {c['file']}  {c['chars']} chars  ~{c['estimated_tokens']} tokens (estimate)")
    for r in res.get("files", []):
        print(f"{r['file']}: {r['chars']} chars, ~{r['estimated_tokens']} tokens (estimate)")
    if "total_estimated_tokens" in res:
        print(f"TOTAL ~{res['total_estimated_tokens']} tokens (estimate)")
    tag = {"error": "[ERR] ", "warn": "[WARN]", "info": "[INFO]"}
    for f in res.get("findings", []):
        where = f.get("file", "") + (f" ({f['server']})" if f.get("server") else "")
        print(f"{tag[f['severity']]} {f['code']:<24} {where} - {f['message']}")
    if "error_count" in res:
        print(f"-- {res['error_count']} error(s), {res['warn_count']} warning(s)")


def main(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    json_mode = "--json" in argv
    rest = [a for a in argv if a != "--json"]
    try:
        args = build_parser().parse_args((["--json"] if json_mode else []) + rest)
    except SystemExit as se:
        return int(se.code) if isinstance(se.code, int) else 2
    fn = {"scan": cmd_scan, "lint-config": cmd_lint, "estimate-context": cmd_estimate}[args.cmd]
    res, rc = fn(args)
    if json_mode:
        print(json.dumps(res, indent=2))
    else:
        _human(res)
    return rc


if __name__ == "__main__":
    sys.exit(main())
