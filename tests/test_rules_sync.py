"""scripts/sync_rules.py generates every other tool's persona and rules from the claude-code kit."""

from __future__ import annotations

import importlib.util
import io
import shutil
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
SCRIPT = REPO_ROOT / "scripts" / "sync_rules.py"

CLAUDE = Path("agents/kits/claude_code/templates/claude/rules")
OPENCODE = Path("agents/kits/opencode/templates/opencode/rules")
CURSOR = Path("agents/kits/cursor/templates/cursor/rules")
TEMPLATE_DIRS = (
    Path("agents/kits/claude_code/templates/claude"),
    Path("agents/kits/opencode/templates/opencode"),
    Path("agents/kits/cursor/templates/cursor"),
    Path("agents/kits/codex/templates/codex"),
    Path("agents/kits/gemini/templates/gemini"),
    Path("scripts/partials"),
)
PERSONA = Path("agents/kits/claude_code/templates/claude/CLAUDE.md")
EMBEDDED = {
    "codex": Path("agents/kits/codex/templates/codex/AGENTS.md"),
    "gemini": Path("agents/kits/gemini/templates/gemini/GEMINI.md"),
}
PERSONA_COPIES = {
    **EMBEDDED,
    "opencode": Path("agents/kits/opencode/templates/opencode/AGENTS.md"),
    "cursor": CURSOR / "00-persona.mdc",
}


def _load_script():
    spec = importlib.util.spec_from_file_location("sync_rules", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class SyncRulesTests(unittest.TestCase):
    def setUp(self) -> None:
        self.sync_rules = _load_script()
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        for rel in TEMPLATE_DIRS:
            shutil.copytree(REPO_ROOT / rel, self.root / rel)

    def _run_main(self, argv):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            rc = self.sync_rules.main(argv, root=self.root)
        return rc, out.getvalue(), err.getvalue()

    def test_expected_outputs_cover_rule_copies_and_persona_files(self):
        copies = 2 * len(self.sync_rules.RULES)  # OpenCode and Cursor
        self.assertEqual(len(self.sync_rules.expected_outputs(self.root)), copies + len(PERSONA_COPIES))

    def test_editing_one_rule_reaches_every_tool(self):
        rule = self.root / CLAUDE / "testing-and-verification.md"
        rule.write_text(rule.read_text(encoding="utf-8") + "\n- MARKER-RULE\n", encoding="utf-8")
        self.sync_rules.sync(self.root, True)
        for rel in (*EMBEDDED.values(), OPENCODE / "testing-and-verification.md", CURSOR / "testing-and-verification.mdc"):
            self.assertIn("- MARKER-RULE", (self.root / rel).read_text(encoding="utf-8"), rel)

    def test_editing_the_persona_reaches_every_tool(self):
        persona = self.root / PERSONA
        text = persona.read_text(encoding="utf-8")
        text = text.replace("## Communication\n", "## Communication\n\nMARKER-PERSONA\n")
        persona.write_text(text, encoding="utf-8")
        self.sync_rules.sync(self.root, True)
        for tool, rel in PERSONA_COPIES.items():
            self.assertIn("MARKER-PERSONA", (self.root / rel).read_text(encoding="utf-8"), tool)

    def test_headings_are_nested_but_code_blocks_are_not_touched(self):
        text = "# Title\n\n## Part\n\n```bash\n# a comment\n```\n\n~~~\n## also code\n~~~\n### Deep\n#hashtag\n"
        self.assertEqual(
            self.sync_rules.demote_headings(text, 2),
            "### Title\n\n#### Part\n\n```bash\n# a comment\n```\n\n~~~\n## also code\n~~~\n##### Deep\n#hashtag\n",
        )

    def test_headings_too_deep_to_nest_are_refused(self):
        with self.assertRaises(self.sync_rules.SourceError):
            self.sync_rules.demote_headings("##### Five\n", 2)

    def test_unclosed_code_fence_is_refused(self):
        """In a combined file it would turn every following rule into a code block."""
        rule = self.root / CLAUDE / "backend-engineering.md"
        rule.write_text(rule.read_text(encoding="utf-8") + "\n```bash\nmake\n", encoding="utf-8")
        before = (self.root / EMBEDDED["codex"]).read_bytes()
        rc, _out, err = self._run_main([])
        self.assertEqual(rc, 2)
        self.assertIn("code fence", err)
        self.assertIn("backend-engineering.md", err)
        self.assertEqual((self.root / EMBEDDED["codex"]).read_bytes(), before)

    def test_embedded_spacing_does_not_depend_on_trailing_newlines(self):
        self.sync_rules.sync(self.root, True)
        expected = (self.root / EMBEDDED["codex"]).read_text(encoding="utf-8")
        rule = self.root / CLAUDE / "backend-engineering.md"
        text = rule.read_text(encoding="utf-8").rstrip("\n")
        for ending in ("", "\n\n\n"):
            rule.write_text(text + ending, encoding="utf-8")
            self.sync_rules.sync(self.root, True)
            self.assertEqual((self.root / EMBEDDED["codex"]).read_text(encoding="utf-8"), expected)

    def test_missing_persona_section_is_an_error_not_a_silent_gap(self):
        persona = self.root / PERSONA
        text = persona.read_text(encoding="utf-8").replace("## Engineering Standards", "## Standards")
        persona.write_text(text, encoding="utf-8")
        rc, _out, err = self._run_main([])
        self.assertEqual(rc, 2)
        self.assertIn("Engineering Standards", err)

    def test_cursor_output_has_frontmatter_and_canonical_body(self):
        name = "security-and-data-safety"
        out = self.sync_rules.expected_outputs(self.root)[self.root / CURSOR / f"{name}.mdc"]
        canonical = (self.root / CLAUDE / f"{name}.md").read_text(encoding="utf-8")
        self.assertTrue(out.startswith("---\ndescription: "))
        self.assertIn("\nalwaysApply: true\n---\n\n", out)
        self.assertTrue(out.endswith(canonical))

    def test_sync_write_then_check_is_clean_and_idempotent(self):
        (self.root / OPENCODE / "backend-engineering.md").write_text("stale\n", encoding="utf-8")
        self.assertTrue(self.sync_rules.sync(self.root, True))
        self.assertEqual(self.sync_rules.sync(self.root, False), [])
        self.assertEqual(self.sync_rules.sync(self.root, True), [])
        for path in self.sync_rules.expected_outputs(self.root):
            self.assertNotIn(b"\r", path.read_bytes(), f"{path} has CR")

    def test_check_reports_edited_copy(self):
        self.sync_rules.sync(self.root, True)
        copy = self.root / OPENCODE / "backend-engineering.md"
        copy.write_text(copy.read_text(encoding="utf-8") + "x", encoding="utf-8")
        stale = self.sync_rules.sync(self.root, False)
        self.assertIn(copy, stale)
        self.assertNotIn(self.root / CLAUDE / "backend-engineering.md", stale)

    def test_check_reports_missing_destination(self):
        self.sync_rules.sync(self.root, True)
        missing = self.root / CURSOR / "go-backend-engineering.mdc"
        missing.unlink()
        self.assertIn(missing, self.sync_rules.sync(self.root, False))

    def test_main_check_exit_codes(self):
        rc, _out, _err = self._run_main([])  # write mode
        self.assertEqual(rc, 0)
        rc, _out, _err = self._run_main(["--check"])
        self.assertEqual(rc, 0)
        copy = self.root / CURSOR / "backend-engineering.mdc"
        copy.write_text(copy.read_text(encoding="utf-8") + "x", encoding="utf-8")
        rc, out, _err = self._run_main(["--check"])
        self.assertEqual(rc, 1)
        self.assertIn(str(copy), out)
        self.assertIn("python3 scripts/sync_rules.py", out)

    def test_missing_canonical_exits_2(self):
        (self.root / CLAUDE / "backend-engineering.md").unlink()
        rc, _out, err = self._run_main(["--check"])
        self.assertEqual(rc, 2)
        self.assertIn("backend-engineering.md", err)

    def test_new_canonical_rule_is_reported(self):
        self.sync_rules.sync(self.root, True)
        (self.root / CLAUDE / "new-rule.md").write_text("# New Rule\n", encoding="utf-8")
        rc, out, _err = self._run_main(["--check"])
        self.assertEqual(rc, 1)
        self.assertIn("new-rule.md", out)

    def test_orphan_copies_are_reported(self):
        self.sync_rules.sync(self.root, True)
        (self.root / OPENCODE / "orphan.md").write_text("x\n", encoding="utf-8")
        (self.root / CURSOR / "orphan-too.mdc").write_text("x\n", encoding="utf-8")
        rc, out, _err = self._run_main(["--check"])
        self.assertEqual(rc, 1)
        self.assertIn("orphan.md", out)
        self.assertIn("orphan-too.mdc", out)

    def test_crlf_canonical_is_written_as_lf(self):
        canonical = self.root / CLAUDE / "backend-engineering.md"
        canonical.write_bytes(canonical.read_bytes().replace(b"\n", b"\r\n"))
        self.sync_rules.sync(self.root, True)
        for path in self.sync_rules.expected_outputs(self.root):
            self.assertNotIn(b"\r", path.read_bytes(), f"{path} has CR")


class RepoTemplateTests(unittest.TestCase):
    """The committed templates, not a temp copy."""

    def test_repo_templates_are_in_sync(self):
        stale = _load_script().sync(REPO_ROOT, False)
        self.assertEqual(
            stale,
            [],
            "stale rule copies (canonical: claude-code rules); run `python3 scripts/sync_rules.py`:\n"
            + "\n".join(str(path) for path in stale),
        )

    def test_embedded_kits_have_a_section_per_rule(self):
        embedded = (
            REPO_ROOT / "agents/kits/codex/templates/codex/AGENTS.md",
            REPO_ROOT / "agents/kits/gemini/templates/gemini/GEMINI.md",
        )
        for name in _load_script().RULES:
            title = (REPO_ROOT / CLAUDE / f"{name}.md").read_text(encoding="utf-8").splitlines()[0]
            self.assertTrue(title.startswith("# "), f"{name}: first line is not an H1")
            heading = "### " + title[2:]
            for path in embedded:
                lines = path.read_text(encoding="utf-8").splitlines()
                self.assertIn(heading, lines, f"{path.name} lacks section {heading!r}")

    def test_every_canonical_line_reaches_the_embedded_files(self):
        """A rule that exists only in the Claude Code kit is how the copies drifted apart before."""
        sources = [REPO_ROOT / CLAUDE / f"{name}.md" for name in _load_script().RULES]
        for tool, rel in EMBEDDED.items():
            lines = {line.strip() for line in (REPO_ROOT / rel).read_text(encoding="utf-8").splitlines()}
            for source in sources:
                for line in source.read_text(encoding="utf-8").splitlines():
                    if line.strip() and not line.startswith("#"):
                        self.assertIn(line.strip(), lines, f"{tool} lacks a line of {source.name}")

    def test_generated_files_name_only_their_own_tool(self):
        foreign = {
            "codex": ("CLAUDE.md", "~/.claude", "GEMINI.md", ".opencode"),
            "gemini": ("CLAUDE.md", "~/.claude", ".codex", ".opencode"),
            "opencode": ("CLAUDE.md", "~/.claude", "GEMINI.md", ".codex"),
            "cursor": ("CLAUDE.md", "~/.claude", "GEMINI.md", ".codex", ".opencode"),
        }
        for tool, words in foreign.items():
            text = (REPO_ROOT / PERSONA_COPIES[tool]).read_text(encoding="utf-8")
            for word in words:
                self.assertNotIn(word, text, tool)

    def test_codex_file_leaves_room_for_repo_instructions(self):
        """Codex reads at most 32 KiB of global plus repo instructions."""
        self.assertLess(len((REPO_ROOT / EMBEDDED["codex"]).read_bytes()), 24 * 1024)

    def test_gemini_file_fits_antigravitys_per_file_limit(self):
        """Antigravity truncates rule files over 24,000 bytes."""
        self.assertLess(len((REPO_ROOT / EMBEDDED["gemini"]).read_bytes()), 24_000)

    def test_repo_rule_inventory_is_complete(self):
        self.assertEqual(_load_script().inventory_problems(REPO_ROOT), [])


if __name__ == "__main__":
    unittest.main()
