# Cursor / Grok Build Kit

[← Back to README](../../README.md)

Cursor was renamed Grok Build on 2026-11-30. It
[still reads `.cursor/rules/*.mdc`](https://docs.grok.com/build/agents-window/rules),
so the kit keeps the name `cursor`, and `doctor` accepts either command.

Portable setup for senior backend engineering. Installs rule files
into `.cursor/rules/` as `.mdc` files. Each file has YAML frontmatter
(`description`, `globs`, `alwaysApply`) so Cursor can selectively load rules
based on file type.

## Install per project

```bash
vibe kits cursor install --home <repo> --dry-run
vibe kits cursor install --home <repo> --yes
```

This writes to `<repo>/.cursor/rules/`, the location Cursor documents. Pass the
same `--home <repo>` to `doctor`, `diff` and `uninstall`.

Without `--home`, the kit targets `~/.cursor/rules/`. Cursor does not reliably
load rules from there, so `install` and `doctor` print a warning. The exit code
does not change.

When an install replaces a rule file you edited, the old copy goes to
`.cursor/backups/`. Add that directory to the project's `.gitignore`.

## Commands

```bash
vibe kits cursor doctor
vibe kits cursor install --dry-run
vibe kits cursor install --yes
vibe kits cursor diff
vibe kits cursor uninstall --yes
```

## What it installs

Six `.mdc` files into `.cursor/rules/`:

| File | `alwaysApply` | Scope |
|------|---------------|-------|
| `00-persona.mdc` | `true` | persona: risk policy, when to ask, claims and evidence, self-review |
| `backend-engineering.mdc` | `true` | architecture, APIs, consistency, running in production |
| `security-and-data-safety.mdc` | `true` | authz, secrets, injection, tenant isolation |
| `testing-and-verification.mdc` | `true` | test-first, test quality, verification order |
| `go-backend-engineering.mdc` | `false` | Go-specific rules; globs `**/*.go` |
| `database-and-operations.mdc` | `false` | migrations, backfills, queries; globs DB file patterns |

All six are generated from the Claude Code kit's persona and rules by
`scripts/sync_rules.py`. Contributors should edit the Claude Code copy and run
the script.
