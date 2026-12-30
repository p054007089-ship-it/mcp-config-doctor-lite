# MCP Config Doctor Lite - read-only MCP config + AI context checker

[![License: MIT](https://img.shields.io/badge/License-MIT-brightgreen.svg)](LICENSE)
[![Python: 3.9+ stdlib only](https://img.shields.io/badge/Python-3.9%2B_zero_deps-blue.svg)](#quick-start)
[![Glama Score](https://glama.ai/mcp/servers/p054007089-ship-it/mcp-config-doctor-lite/badges/score.svg)](https://glama.ai/mcp/servers/p054007089-ship-it/mcp-config-doctor-lite)

<p align="center">
  <strong><a href="https://p054007089.itch.io/mcp-config-doctor" target="_blank" rel="noopener">&#9654; Free Browser MCP Config Checker on itch.io (No Signup)</a></strong>
  &nbsp;&middot;&nbsp;
  <a href="https://p054007089.itch.io/mcp-config-doctor" target="_blank" rel="noopener">Full 8-Tool Local MCP Server + TOML/Secret Audit ($2.99)</a>
</p>

A tiny, **zero-dependency** Python CLI that checks the two things that quietly break AI coding setups:

1. **MCP server config files** (`mcpServers` JSON) that point at executables or paths that do not exist, repeat a server name, or leave env values empty.
2. **Context files** (`CLAUDE.md`, `AGENTS.md`, `.cursorrules`, `GEMINI.md`) that grew so large they eat your prompt budget.

Everything is **read-only**. Lite ships both a 3-command CLI (`mcpdoctor_lite.py`) and a minimal **2-tool stdio MCP server** (`mcp_doctor_lite_server.py`). Neither launches your configured servers, writes to your configs, or makes network calls.

## Example Output (Synthetic Fixture)

```text
$ python3 mcpdoctor_lite.py lint-config .mcp.json
[ERROR] duplicate server name: "filesystem"
[ERROR] server "docs": command "uvx-missing" not found on PATH
[WARN]  server "github": env var GITHUB_TOKEN is empty
$ python3 mcpdoctor_lite.py estimate-context .
AGENTS.md   18,400 chars (~4,600 est. tokens)  [REVIEW: consider splitting]
```

*(Example illustrates the exact rule classes covered; exact formatting depends on your config files.)*

## Commands

| Command | What it does |
| :--- | :--- |
| `python3 mcpdoctor_lite.py scan <project_dir>` | Finds MCP config files at their documented locations plus context files, with server counts and size. |
| `python3 mcpdoctor_lite.py lint-config <file.json>` | Lints an `mcpServers` JSON config: invalid JSON, duplicate server names, missing `command`/`url`, command not on `PATH`, missing absolute paths in `args`, empty `env` values, `command` that secretly contains arguments. |
| `python3 mcpdoctor_lite.py estimate-context <project_dir>` | Size and **estimated** token count (`ceil(characters / 4)`) for context files, with a review threshold. |

Add `--json` for machine-readable output. Exit codes: `0` clean, `1` lint errors, `2` usage/input error.

## Quick start

```bash
git clone https://github.com/p054007089-ship-it/mcp-config-doctor-lite.git
cd mcp-config-doctor-lite

python3 mcpdoctor_lite.py scan /path/to/your/project
python3 mcpdoctor_lite.py lint-config /path/to/your/project/.mcp.json
python3 mcpdoctor_lite.py estimate-context /path/to/your/project
python3 -I -m unittest discover -s tests      # run the bundled tests
```

## Optional: Lite stdio MCP Server (2 read-only tools)

`mcp_doctor_lite_server.py` speaks JSON-RPC 2.0 over `stdio` (diagnostics go strictly to `stderr`; `stdout` carries JSON-RPC only). It exposes two read-only tools: `mcp_doctor_scan` and `mcp_doctor_lint_json` (JSON only; no TOML, secret scan, or handshake probe).

Example `mcpServers` entry for Claude Code (`.mcp.json`) or Cursor (`.cursor/mcp.json`):

```json
{
  "mcpServers": {
    "mcp-config-doctor-lite": {
      "command": "python3",
      "args": ["/path/to/mcp-config-doctor-lite/mcp_doctor_lite_server.py"]
    }
  }
}
```

Documented config locations the `scan` command knows about:

| Tool | Project | User |
| :--- | :--- | :--- |
| Claude Code | `.mcp.json` | `~/.claude.json` |
| Cursor | `.cursor/mcp.json` | `~/.cursor/mcp.json` |
| Codex (TOML) | `.codex/config.toml` | `~/.codex/config.toml` |
| Windsurf | - | `~/.codeium/windsurf/mcp_config.json` |
| Antigravity | **unverified, not auto-detected** | **unverified** |

User-level files are only read when you pass `--include-user-level` to `scan`.

## Honest scope

- Checks are **static** and written to each tool's *documented* config format; they are verified by this repo's automated unit tests. They were **not** live-tested inside each IDE.
- Token numbers are a rough **estimate** (`characters / 4`), not a vendor tokenizer count.
- Lite lints JSON configs only. TOML (Codex) files are listed by `scan` but not linted here.
- Built with the Python 3.9+ standard library only. AI coding assistants were used while writing it. MIT licensed.

## Lite vs Pro

| Capability | Lite (this repo, MIT) | [MCP Config Doctor Pro ($2.99 on itch.io — Free Browser Check)](https://p054007089.itch.io/mcp-config-doctor) |
| :--- | :---: | :---: |
| `scan`, JSON config lint, context size estimate | Included | Included |
| Minimal read-only stdio MCP server (2 tools: `mcp_doctor_scan`, `mcp_doctor_lint_json`) | Included | Included |
| Full local stdio MCP server exposing 8 diagnostic tools to your agent | - | Included |
| Codex TOML validation (Python 3.11+) | - | Included |
| Masked secret scan (`sk-`, `ghp_`, `AKIA`, private keys...) | - | Included |
| Handshake probe (`initialize` + `tools/list`; dry-run by default, needs `--allow-exec`) | - | Included |
| `tools/list` schema lint | - | Included |
| Context audit: duplicate lines, dead path references, hardcoded home paths, heuristic contradictions | - | Included |
| `AGENTS.md` starter generator, `mcpServers` JSON to Codex TOML converter | - | Included |
| Full end-to-end unit test suite + example configs for 4 clients | - | Included |

## Related Free Daily Resource

- **Free Browser Dev Tools (Zero Signup on itch.io)** & **Visual Studio (12 Live Demos)**: [itch.io collection](https://itch.io/c/8748367/free-browser-dev-productivity-tools-zero-signup) · [papergrid27-visual-tasks gallery](https://p054007089-ship-it.github.io/papergrid27-visual-tasks/).
- **AI Builder & MCP Signal Daily (Free Top-5 Archive)**: Ad-free primary-source links verified `HTTP 200` (zero social-platform scraping, zero copied articles) — [read on GitHub](https://github.com/p054007089-ship-it/daily-ai-signal-digest) or [subscribe to the full 4-track briefing on Gumroad ($2.88/mo or $25/yr · Pro $9.99/mo or $89/yr)](https://hocheung5.gumroad.com/l/ai-builder-signal-daily).

## License

MIT - see [LICENSE](LICENSE).

## Glama MCP Server Listing

[![mcp-config-doctor-lite MCP server](https://glama.ai/mcp/servers/p054007089-ship-it/mcp-config-doctor-lite/badges/score.svg)](https://glama.ai/mcp/servers/p054007089-ship-it/mcp-config-doctor-lite)

Browse tools, check the quality score, or test this server online via [MCP Inspector](https://glama.ai/mcp/inspector) on its [Glama listing](https://glama.ai/mcp/servers/p054007089-ship-it/mcp-config-doctor-lite).
