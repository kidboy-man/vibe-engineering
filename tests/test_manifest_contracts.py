from __future__ import annotations

import json
import re
import sys
import unittest
from pathlib import Path

try:
    import tomllib
except ModuleNotFoundError:  # Python < 3.11
    import tomli as tomllib  # type: ignore[no-redef]

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from agents.kits.claude_code import installer as claude_installer
from agents.kits.guardrails import installer as guardrails_installer
from agents.kits.opencode import installer as opencode_installer
from agents.kits.second_brain import installer as second_brain_installer
from agents.kits.wikify import installer as wikify_installer


ROOT = Path(__file__).resolve().parent.parent
PYPROJECT = ROOT / "pyproject.toml"


def _normalize_glob(g: str) -> str:
    """Collapse redundant `**` segments so duplicates compare equal."""
    while "/**/**" in g:
        g = g.replace("/**/**", "/**")
    return g


def _glob_matches(glob: str, path: str) -> bool:
    """setuptools-style glob match: `**` matches any depth, `*` matches one segment."""
    parts = re.split(r"/\*\*", glob)
    pattern = re.escape(parts[0])
    for tail in parts[1:]:
        pattern += r"(?:/.*)?"
        pattern += re.escape(tail)
    pattern = pattern.replace(r"\*", r"[^/]*")
    return re.fullmatch(pattern, path) is not None


class PackageDataGlobTests(unittest.TestCase):
    def test_package_data_globs_cover_every_kit(self) -> None:
        data = tomllib.loads(PYPROJECT.read_text(encoding="utf-8"))
        globs = data["tool"]["setuptools"]["package-data"]["agents"]
        kits = {p.name for p in (ROOT / "agents" / "kits").iterdir() if p.is_dir()}
        for kit in kits:
            probe = f"kits/{kit}/templates/any.md"
            covered = any(_glob_matches(g, probe) for g in globs)
            self.assertTrue(covered, f"no glob covers kit {kit!r}")

    def test_package_data_globs_have_no_redundant_subset(self) -> None:
        data = tomllib.loads(PYPROJECT.read_text(encoding="utf-8"))
        globs = list(data["tool"]["setuptools"]["package-data"]["agents"])
        normalized = [_normalize_glob(g) for g in globs]
        self.assertEqual(
            len(normalized),
            len(set(normalized)),
            f"redundant globs after normalization: {globs}",
        )


class ManifestCacheExclusionTests(unittest.TestCase):
    def test_manifest_excludes_python_cache_files(self) -> None:
        manifest = (ROOT / "MANIFEST.in").read_text(encoding="utf-8")
        self.assertIn("global-exclude __pycache__", manifest)
        self.assertIn("global-exclude *.py[cod]", manifest)


class ManifestSurfaceTests(unittest.TestCase):
    def _assert_manifest_surface(self, installer_module, kit_name: str) -> None:
        template_dir = installer_module._template_dir()
        manifest = json.loads((template_dir / "manifest.json").read_text(encoding="utf-8"))
        self.assertEqual(manifest["kit"], kit_name)
        for rel in manifest["managed_files"]:
            with self.subTest(kit=kit_name, rel=rel):
                path = template_dir / rel
                self.assertTrue(path.exists(), f"missing managed file: {path}")
                self.assertTrue(
                    path.resolve().is_relative_to(template_dir.resolve()),
                    f"managed file escapes template root: {path}",
                )

    def test_claude_manifest_surface(self) -> None:
        self._assert_manifest_surface(claude_installer, "claude-code")

    def test_opencode_manifest_surface(self) -> None:
        self._assert_manifest_surface(opencode_installer, "opencode")

    def test_second_brain_manifest_surface(self) -> None:
        self._assert_manifest_surface(second_brain_installer, "second-brain")

    def test_guardrails_manifest_surface(self) -> None:
        self._assert_manifest_surface(guardrails_installer, "guardrails")

    def test_wikify_manifest_surface(self) -> None:
        self._assert_manifest_surface(wikify_installer, "wikify")


class SetupCommandTests(unittest.TestCase):
    """/clone-setup describes the kit's files, so it goes stale when a rule is added or dropped."""

    def test_clone_setup_lists_exactly_the_shipped_rules(self) -> None:
        for module in (claude_installer, opencode_installer):
            template_dir = module._template_dir()
            manifest = json.loads((template_dir / "manifest.json").read_text(encoding="utf-8"))
            text = (template_dir / "commands" / "clone-setup.md").read_text(encoding="utf-8")
            with self.subTest(kit=manifest["kit"]):
                shipped = {rel for rel in manifest["managed_files"] if rel.startswith("rules/")}
                self.assertEqual(set(re.findall(r"rules/[a-z-]+\.md", text)), shipped)

    def test_templates_contain_no_machine_specific_home_paths(self) -> None:
        pattern = re.compile(r"/Users/[a-z]|/home/[a-z]|-Users-[a-z]", re.IGNORECASE)
        for path in sorted((ROOT / "agents" / "kits").glob("*/templates/**/*")):
            if path.is_file() and path.suffix in {".md", ".mdc", ".json", ".jsonc", ".toml"}:
                self.assertNotRegex(path.read_text(encoding="utf-8"), pattern, str(path))


class ManifestParityTests(unittest.TestCase):
    """Verify each real kit manifest includes the expected file categories."""

    def _load_manifest(self, installer_module) -> dict:
        template_dir = installer_module._template_dir()
        return json.loads((template_dir / "manifest.json").read_text(encoding="utf-8"))

    def _managed_files(self, installer_module) -> set[str]:
        return set(self._load_manifest(installer_module)["managed_files"])

    def test_claude_has_persona_root_file(self) -> None:
        files = self._managed_files(claude_installer)
        self.assertIn("CLAUDE.md", files)

    def test_opencode_has_persona_root_file(self) -> None:
        files = self._managed_files(opencode_installer)
        self.assertIn("AGENTS.md", files)

    def test_claude_has_rules_files(self) -> None:
        files = self._managed_files(claude_installer)
        rules = {f for f in files if f.startswith("rules/")}
        self.assertTrue(rules, "claude manifest missing rules files")

    def test_opencode_has_rules_files(self) -> None:
        files = self._managed_files(opencode_installer)
        rules = {f for f in files if f.startswith("rules/")}
        self.assertTrue(rules, "opencode manifest missing rules files")

    def test_claude_has_agents_files(self) -> None:
        files = self._managed_files(claude_installer)
        agents = {f for f in files if f.startswith("agents/")}
        self.assertTrue(agents, "claude manifest missing agents files")

    def test_opencode_has_agents_files(self) -> None:
        files = self._managed_files(opencode_installer)
        agents = {f for f in files if f.startswith("agents/")}
        self.assertTrue(agents, "opencode manifest missing agents files")

    def test_claude_has_commands_files(self) -> None:
        files = self._managed_files(claude_installer)
        commands = {f for f in files if f.startswith("commands/")}
        self.assertTrue(commands, "claude manifest missing commands files")

    def test_opencode_has_commands_files(self) -> None:
        files = self._managed_files(opencode_installer)
        commands = {f for f in files if f.startswith("commands/")}
        self.assertTrue(commands, "opencode manifest missing commands files")

    def test_claude_has_vibe_engineering_skill(self) -> None:
        files = self._managed_files(claude_installer)
        self.assertIn("skills/vibe-engineering/SKILL.md", files)

    def test_opencode_has_vibe_engineering_skill(self) -> None:
        files = self._managed_files(opencode_installer)
        self.assertIn("skills/vibe-engineering/SKILL.md", files)

    def test_claude_has_settings_fragment(self) -> None:
        manifest = self._load_manifest(claude_installer)
        self.assertIn("settings_fragment", manifest)
        self.assertTrue(manifest["settings_fragment"])

    def test_opencode_has_settings_fragment(self) -> None:
        manifest = self._load_manifest(opencode_installer)
        self.assertIn("settings_fragment", manifest)
        self.assertTrue(manifest["settings_fragment"])

    def test_opencode_rules_match_claude_rules(self) -> None:
        """Both kits ship the same rule files; scripts/sync_rules.py keeps their text equal."""
        claude_rules = {f for f in self._managed_files(claude_installer) if f.startswith("rules/")}
        opencode_rules = {f for f in self._managed_files(opencode_installer) if f.startswith("rules/")}
        self.assertEqual(opencode_rules, claude_rules)


if __name__ == "__main__":
    unittest.main()
