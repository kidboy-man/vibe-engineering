---
description: Set up Claude Code on a new machine with the vibe-engineering kit, and report what was installed.
---

Set up this Claude Code installation with the `vibe-engineering` kit. Do every step and report what was created and what already existed.

## Step 1: Install the kit

Preview first. The installer manages only safe, non-secret files and backs up files it changes:

```bash
vibe kits claude-code install --dry-run
```

If `vibe` is not on PATH, install it with `pipx install vibe-kits` and run the preview again.

If the preview says it will update a file the user may have edited, such as `CLAUDE.md`, show the output of `vibe kits claude-code diff` and ask before you continue. Then install:

```bash
vibe kits claude-code install --yes
vibe kits claude-code doctor
```

Do not write `~/.claude/CLAUDE.md` or the rules by hand. The kit owns those files.

## Step 2: Verify the files

Check that these exist in `~/.claude/`:

```
CLAUDE.md                                # persona: risk, evidence, self-review
rules/backend-engineering.md             # architecture, APIs, consistency, production
rules/go-backend-engineering.md          # Go standards
rules/testing-and-verification.md        # test-first, test quality, verification order
rules/security-and-data-safety.md        # authorization, tenant isolation, secrets
rules/database-and-operations.md         # schema changes, backfills, queries
agents/backend-tech-lead.md              # architecture and TRD review
agents/go-backend-implementer.md         # Go implementation
agents/security-data-reviewer.md         # security and data isolation review
agents/db-operations-reviewer.md         # migration and query review
agents/tdd-test-engineer.md              # test design and bug reproduction
commands/trd.md                          # /trd
commands/review-go.md                    # /review-go
skills/vibe-engineering/SKILL.md         # TRD to GitHub issues
.vibe-engineering-manifest.json          # what the kit installed
```

## Step 3: Go language server (optional)

If the user works in Go, offer to enable the gopls plugin by merging this into `~/.claude/settings.json`. Keep every other key:

```json
{
  "enabledPlugins": {
    "gopls-lsp@claude-plugins-official": true
  }
}
```

## Step 4: Report

List each file as created, updated or already present, then the `doctor` result and anything that still needs the user.
