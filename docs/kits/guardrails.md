# Guardrails Kit

[← Back to README](../../README.md)

Turns the key safety rules into hooks that
check each tool call before it runs. Installs a guard script and registers it as a pre-tool-use hook
for each agent whose config directory already exists (`~/.claude`, `~/.codex`,
`~/.cursor`); missing agents are skipped, never created.

## Commands

```bash
vibe kits guardrails doctor
vibe kits guardrails install --dry-run
vibe kits guardrails install --yes
vibe kits guardrails install --yes --with-verify   # also gofmt-check Go edits (Claude Code only)
vibe kits guardrails diff
vibe kits guardrails uninstall --yes
```

## What it blocks

Only catastrophic or secret-exposing actions; everything else is allowed.

- `rm -rf` on `/`, `~`, `$HOME`, `.`, `..`, or paths outside the project (`/tmp` is allowed)
- `find` with `-delete` or `-exec rm` on the same targets; in the project or `/tmp` it is allowed once a filter such as `-name` comes before the delete
- `git push --force` / `-f` / `+refspec` (`--force-with-lease` is allowed), `git reset --hard`, `git clean -fdx`, and `git clean -fd` on the whole repo
- `DROP`, `TRUNCATE`, and `DELETE` without `WHERE` passed to `psql` / `mysql` from the shell
- `terraform` / `tofu` / `terragrunt` `destroy` (and `apply -destroy`), `kubectl delete namespace` (`--dry-run` is allowed)
- Reading, copying, or writing `.env*` (not `.env.example`), `*.pem`, `id_rsa*`, `id_ed25519*`, `~/.aws/credentials`, `~/.kube/config`, gcloud and Azure CLI credential files. Creating `.env` from a template is allowed when it cannot overwrite one: `cp -n .env.example .env`, or `cp` right after a `[ -f .env ] ||` / `if [ ! -f .env ]; then` check

The same checks apply inside `bash -c '...'` (also `sh`, `zsh`, `dash`, `ksh`), `eval`,
subshells, `if` / `for` / `while` bodies, `$(...)`, and behind `sudo`, `env`, `timeout`,
`nice` or `xargs`.

Upgrading the package does not update installed hooks. Run `vibe kits guardrails install` again to get new rules.

The guard exits `2` with a reason on stderr, which Claude Code, Codex CLI and
Cursor all treat as "deny". Cursor additionally requires JSON on stdout (empty
output from a permission hook blocks), so its command runs the guard with
`--format=cursor`, which always prints `{"permission": "allow"|"deny", ...}`.
Codex skips new or changed hooks until you trust them once via `/hooks` in the
CLI. The guard fails open on any parse or internal error, and
`VIBE_GUARDRAILS=off` bypasses it for a session. It is a heuristic speed bump,
not a sandbox: shell parsing can be bypassed by obfuscation.

## What it installs

| Agent | Script | Registered in |
|-------|--------|---------------|
| Claude Code | `~/.claude/hooks/vibe-guardrails/guard.py` | `settings.json` `PreToolUse` (Bash, Read, Edit, Write, MultiEdit, NotebookEdit) |
| Codex CLI | `~/.codex/hooks/vibe-guardrails/guard.py` | `config.toml` `[[hooks.PreToolUse]]` (Bash, apply_patch) |
| Cursor | `~/.cursor/hooks/vibe-guardrails/guard.py` | `hooks.json` `beforeShellExecution`, `beforeReadFile`, `preToolUse` (Write) |

`--with-verify` additionally installs `verify.py` and a Claude Code `PostToolUse`
hook that tells the agent when an edited `.go` file is not `gofmt`-clean. Codex and
Cursor are not covered by it. Existing hooks and settings are preserved, changed
files are backed up, and uninstall removes only what this kit registered.

## Grok Build (formerly Cursor)

The desktop app's Agents Window still documents `~/.cursor/hooks.json` with the
events this kit registers.

The terminal app (`grok`) is **not verified**. Its documented hook location is
`~/.grok/hooks/*.json`, and
[its docs](https://docs.grok.com/build/agents-window/hooks) list only
`PreToolUse` and `UserPromptSubmit` as events that can block. Do not assume the
guard runs there; `vibe kits guardrails doctor` warns when `grok` is installed.
The same applies to the Cursor hooks of the `wikify` and `second-brain` kits.
