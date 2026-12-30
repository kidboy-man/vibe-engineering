# OpenCode Kit

[← Back to README](../../README.md)

Portable OpenCode setup for senior backend engineering. Mirrors the Claude Code kit's persona, rules, agents, and commands, adapted to OpenCode's directory layout and config format (`AGENTS.md` for persona, `~/.config/opencode/opencode.jsonc` for config, `~/.config/opencode/{agents,commands,skills,rules}/` for the rest).

## Commands

```bash
vibe kits opencode doctor
vibe kits opencode install --dry-run
vibe kits opencode install --yes
vibe kits opencode diff
vibe kits opencode uninstall --yes
```

## What it installs

Managed files are copied into `$XDG_CONFIG_HOME/opencode` (default: `~/.config/opencode`):

- `AGENTS.md` global senior/staff backend engineering persona
- `rules/*.md` modular operating, Go backend, security/data, database/ops, testing, and uncertainty/sources rules (see [Loading the rules](#loading-the-rules))
- `agents/*.md` custom global subagents for tech lead review, Go implementation, security/data review, DB/ops review, and TDD
- `commands/*.md` reusable slash commands (`/trd`, `/review-go`, `/clone-setup`)
- selected portable skills, currently `skills/vibe-engineering/SKILL.md`
- safe non-secret defaults merged into `opencode.jsonc` (`$schema`, `lsp: true`)
- a manifest at `~/.config/opencode/.vibe-engineering-manifest.json`

The installer respects `$XDG_CONFIG_HOME` and ships a JSONC parser that strips `//` and `/* */` comments and trailing commas so it can read your existing `opencode.jsonc` without losing it.

## Loading the rules

OpenCode does not load `~/.config/opencode/rules/` by itself; the files must be
listed in `instructions`. If none of your global config files (`config.json`,
`opencode.json`, `opencode.jsonc`) sets that key, `install` adds this to
`opencode.jsonc`:

```jsonc
"instructions": ["~/.config/opencode/rules/*.md"]
```

All six rules are then part of every OpenCode prompt.

If you already set `instructions`, or a config file cannot be parsed, the kit
leaves your list alone and prints a warning with the entry to add. Add it to the
file that already has your list: `instructions` in `opencode.jsonc` replaces the
list in `opencode.json`. A relative `rules/*.md` does not work, because OpenCode
searches it from your workspace.

`--no-settings` skips the entry. `doctor` reports whether the rules load, and
`uninstall` removes the entry only if the kit added it.

## AGENTS.md merge behavior

Unlike most managed files, `AGENTS.md` is **merged** with any existing file, never overwritten. The installer injects the persona between `<!-- vibe-engineering-kit:begin -->` and `<!-- vibe-engineering-kit:end -->` markers, leaving your own rules above and below untouched. Re-installs replace only the content between the markers, so the persona body can be upgraded without disturbing your local content. `vibe kits opencode uninstall` strips the marked section; if no other content remains, the file is deleted.

```
<!-- vibe-engineering-kit:begin -->
# Global Engineering Persona
...kit content...
<!-- vibe-engineering-kit:end -->
# My Project Rules
...your content (preserved)...
```
