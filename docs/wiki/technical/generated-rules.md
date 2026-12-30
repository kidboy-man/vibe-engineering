# Generated persona and rules

Only the Claude Code persona and rules are edited by hand. The other tools' files are generated from
them, so a direct edit there is overwritten by the next sync. (src: scripts/sync_rules.py:18-18 `CLAUDE_RULES`) (src: scripts/sync_rules.py:22-22 `PERSONA`)

## What to know before editing

The rule list also sets the order in which rules are embedded in the Codex and Gemini files. A new rule
file has to be added there. (src: scripts/sync_rules.py:30-36 `RULES`)

Codex and Gemini get one combined file, so an unclosed code fence in one rule would turn every later
rule, security included, into a code block. The generator refuses it, along with headings too deep to
nest. (src: scripts/sync_rules.py:105-120 `demote_headings`)

Cursor decides per rule when to load it. The testing rule always loads, so that
test-first also applies while editing source files. (src: scripts/sync_rules.py:52-78 `CURSOR_FRONTMATTER`)
