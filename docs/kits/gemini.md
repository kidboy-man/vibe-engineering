# Gemini CLI / Antigravity CLI Kit

[← Back to README](../../README.md)

Portable Gemini CLI and Antigravity CLI setup for senior backend engineering. Installs a single
`GEMINI.md` file with the full persona, all six engineering rules, and specialist
role descriptions embedded inline. Gemini CLI reads a single global
instructions file, so no separate rule files are needed.

## Antigravity CLI

Google stopped serving Gemini CLI to free, AI Pro and AI Ultra accounts on
2026-06-18; Antigravity CLI (`agy`) replaces it. It
[reads the same `~/.gemini/GEMINI.md`](https://antigravity.google/docs/cli/gcli-migration/),
so an existing install keeps working and the kit is still named `gemini`.
`doctor` accepts either command.

The `guardrails` kit does not cover Antigravity: its hooks use another file and
[ignore exit code 2](https://antigravity.google/docs/hooks/).

## Commands

```bash
vibe kits gemini doctor
vibe kits gemini install --dry-run
vibe kits gemini install --yes
vibe kits gemini diff
vibe kits gemini uninstall --yes
```

## What it installs

`~/.gemini/GEMINI.md` — a single self-contained file containing:

- senior/staff backend engineering persona and operating identity
- task risk policy and autonomy boundaries
- all six modular engineering rules (operating model, Go backend, testing, security/data, database/ops, uncertainty/sources) embedded as sections
- specialist role descriptions for all five subagent modes (backend-tech-lead, go-backend-implementer, security-data-reviewer, db-operations-reviewer, tdd-test-engineer)
- communication style and definition of done

Rules are embedded rather than referenced because Gemini CLI loads a single
instructions file rather than a rules directory.

Contributors: this file is generated. Edit the Claude Code kit's persona or rules (or
`scripts/partials/` for the specialist roles), then run `python3 scripts/sync_rules.py`.
