#!/usr/bin/env python3
"""Generate the opencode, cursor, codex and gemini persona and rules from the claude-code kit.

The claude-code persona (CLAUDE.md) and rules are canonical. Run `python3 scripts/sync_rules.py`
after editing them, or add --check to fail when a copy is stale. Text that only some tools need
lives in `scripts/partials/`. Dev tool only: it is not packaged into the wheel.
"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent

CLAUDE_RULES = Path("agents/kits/claude_code/templates/claude/rules")
OPENCODE_RULES = Path("agents/kits/opencode/templates/opencode/rules")
CURSOR_RULES = Path("agents/kits/cursor/templates/cursor/rules")

PERSONA = Path("agents/kits/claude_code/templates/claude/CLAUDE.md")
OPENCODE_PERSONA = Path("agents/kits/opencode/templates/opencode/AGENTS.md")
CURSOR_PERSONA = CURSOR_RULES / "00-persona.mdc"
CODEX_FILE = Path("agents/kits/codex/templates/codex/AGENTS.md")
GEMINI_FILE = Path("agents/kits/gemini/templates/gemini/GEMINI.md")
PARTIALS = Path("scripts/partials")

# In the order the persona lists them, which is also the order they are embedded.
RULES = (
    "operating-model",
    "go-backend-engineering",
    "testing-and-verification",
    "security-and-data-safety",
    "database-and-operations",
    "uncertainty-and-sources",
)

# The one persona section that differs per tool: how the rules load and which project files win.
STANDARDS = "Engineering Standards"
PROJECT_PRIORITY = (
    "If project-specific {files} exist, treat them as higher-priority context for that project. "
    "Do not apply project-specific assumptions globally unless they are explicitly present in the project.\n"
)
CURSOR_PERSONA_FRONTMATTER = """---
description: Senior backend engineering identity and operating model
globs: ["**/*"]
alwaysApply: true
---
"""

# name -> (description, globs, alwaysApply): frontmatter Cursor uses to decide when to load a rule.
CURSOR_FRONTMATTER: dict[str, tuple[str, tuple[str, ...], bool]] = {
    "database-and-operations": (
        "Database and operations standards — migrations, queries, transactions, observability",
        ("**/*.sql", "**/migrations/**", "**/db/**", "**/database/**", "**/repository/**"),
        False,
    ),
    "go-backend-engineering": (
        "Go backend engineering standards — architecture, error handling, concurrency, API design",
        ("**/*.go", "**/go.mod", "**/go.sum"),
        False,
    ),
    "operating-model": (
        "Engineering operating model — workflow, risk classification, scope discipline",
        ("**/*",),
        True,
    ),
    "security-and-data-safety": (
        "Security and data safety standards — authz, secrets, injection, tenant isolation",
        ("**/*",),
        True,
    ),
    "testing-and-verification": (
        "Testing and verification standards — TDD, test quality, verification strategy",
        ("**/*_test.go", "**/test_*.py", "**/*.test.ts", "**/*.spec.ts"),
        False,
    ),
    "uncertainty-and-sources": (
        "Uncertainty and sources — epistemic honesty, citation standards, fact-checking",
        ("**/*",),
        True,
    ),
}


class SourceError(Exception):
    """A canonical file does not have the shape the generator relies on."""


def _read(path: Path) -> str:
    """Read as text with universal newlines, so a CRLF checkout compares and syncs as LF."""
    return path.read_text(encoding="utf-8")


def _write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="\n") as fh:
        fh.write(text)


def _render_mdc(name: str, body: str) -> str:
    description, globs, always_apply = CURSOR_FRONTMATTER[name]
    globs_text = "[" + ", ".join(f'"{glob}"' for glob in globs) + "]"
    return (
        f"---\ndescription: {description}\nglobs: {globs_text}\n"
        f"alwaysApply: {str(always_apply).lower()}\n---\n\n{body}"
    )


def demote_headings(text: str, levels: int) -> str:
    """Nest Markdown headings *levels* deeper, leaving fenced code alone."""
    out = []
    fence = ""
    for line in text.splitlines(keepends=True):
        marker = re.match(r"\s*(```|~~~)", line)
        if marker and fence in ("", marker.group(1)):
            fence = "" if fence else marker.group(1)
        elif not fence and (heading := re.match(r"(#+) ", line)):
            if len(heading.group(1)) + levels > 6:
                raise SourceError(f"heading too deep to nest: {line.strip()!r}")
            line = "#" * levels + line
        out.append(line)
    if fence:
        raise SourceError("unclosed code fence; it would swallow every rule after it")
    return "".join(out)


def _persona_parts(root: Path) -> tuple[str, str]:
    """The persona text before and after its tool-specific Engineering Standards section."""
    before, marker, rest = _read(root / PERSONA).partition(f"\n## {STANDARDS}\n")
    _standards, next_heading, after = rest.partition("\n## ")
    if not marker or not next_heading:
        raise SourceError(f"{PERSONA} needs a '## {STANDARDS}' section followed by another section")
    return before, f"## {after}"


def _embedded_rule(root: Path, name: str) -> str:
    path = CLAUDE_RULES / f"{name}.md"
    try:
        return demote_headings(_read(root / path), 2).strip("\n") + "\n"
    except SourceError as exc:
        raise SourceError(f"{path}: {exc}") from exc


def _render_embedded(root: Path, project_files: str) -> str:
    """One self-contained file, for tools that load a single global instructions file."""
    before, after = _persona_parts(root)
    rules = [_embedded_rule(root, name) for name in RULES]
    standards = [f"## {STANDARDS}\n", PROJECT_PRIORITY.format(files=project_files), *rules]
    return "\n".join([before, *standards, _read(root / PARTIALS / "specialist-roles.md"), after])


def _render_opencode_persona(root: Path) -> str:
    before, after = _persona_parts(root)
    standards = (
        f"## {STANDARDS}\n\n"
        "Follow these detailed global rules. They load through `instructions` in `opencode.jsonc`; if their text is "
        "not in your context, read the relevant file from `~/.config/opencode/` before you start:\n\n"
        + "".join(f"- `rules/{name}.md`\n" for name in RULES)
    )
    priority = PROJECT_PRIORITY.format(files="`AGENTS.md` or `.opencode/rules/*.md` files")
    return "\n".join([before, standards, priority, _read(root / PARTIALS / "opencode-subagents.md"), after])


def _render_cursor_persona(root: Path) -> str:
    # Cursor loads each rule file by its own frontmatter, so the persona does not list them.
    before, after = _persona_parts(root)
    return "\n".join([CURSOR_PERSONA_FRONTMATTER, before, after])


def expected_outputs(root: Path) -> dict[Path, str]:
    """Map every generated destination to the exact content it must have."""
    outputs: dict[Path, str] = {
        root / OPENCODE_PERSONA: _render_opencode_persona(root),
        root / CURSOR_PERSONA: _render_cursor_persona(root),
        root / CODEX_FILE: _render_embedded(root, "`AGENTS.md` files"),
        root / GEMINI_FILE: _render_embedded(root, "`GEMINI.md`, `AGENTS.md` or `.gemini/` files"),
    }
    for name in RULES:
        body = _read(root / CLAUDE_RULES / f"{name}.md")
        outputs[root / OPENCODE_RULES / f"{name}.md"] = body
        outputs[root / CURSOR_RULES / f"{name}.mdc"] = _render_mdc(name, body)
    return outputs


def inventory_problems(root: Path) -> list[str]:
    """Rule files on disk that RULES does not account for: a new canonical rule or an orphaned copy."""
    known = {
        root / CLAUDE_RULES: ("*.md", {f"{name}.md" for name in RULES}),
        root / OPENCODE_RULES: ("*.md", {f"{name}.md" for name in RULES}),
        root / CURSOR_RULES: ("*.mdc", {f"{name}.mdc" for name in RULES} | {"00-persona.mdc"}),
    }
    problems = []
    for directory, (pattern, names) in known.items():
        for path in sorted(directory.glob(pattern)):
            if path.name not in names:
                problems.append(f"unexpected rule file {path} (add it to RULES and CURSOR_FRONTMATTER, or remove it)")
    return problems


def sync(root: Path, write: bool) -> list[Path]:
    """Return destinations that differ from the canonical text; rewrite them when *write*."""
    outputs = expected_outputs(root)
    stale = [path for path, text in outputs.items() if not path.is_file() or _read(path) != text]
    if write:
        for path in stale:
            _write(path, outputs[path])
    return stale


def main(argv: list[str] | None = None, root: Path = REPO_ROOT) -> int:
    parser = argparse.ArgumentParser(description="Generate the other kits' persona and rules from claude-code.")
    parser.add_argument("--check", action="store_true", help="Exit 1 if any copy is stale; write nothing")
    args = parser.parse_args(argv)

    try:
        stale = sync(root, write=not args.check)
    except FileNotFoundError as exc:
        print(f"error: canonical rule file not found: {exc.filename}", file=sys.stderr)
        return 2
    except SourceError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2

    problems = inventory_problems(root)
    label = "stale" if args.check else "updated"
    for path in stale:
        print(f"{label}: {path}")
    for problem in problems:
        print(f"error: {problem}")
    if args.check and stale:
        print("Run: python3 scripts/sync_rules.py")
    if problems or (args.check and stale):
        return 1
    if not stale:
        print("rule copies are in sync")
    return 0


if __name__ == "__main__":
    sys.exit(main())
