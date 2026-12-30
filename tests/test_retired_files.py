"""Files a newer kit no longer ships are removed on install, but only when provably unmodified."""

from __future__ import annotations

import dataclasses
import io
import json
import shutil
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

from agents import installer_core as core
from agents.kit_registry import KITS
from agents.kits.claude_code import installer as claude
from agents.kits.codex import installer as codex
from agents.kits.cursor import installer as cursor
from agents.kits.gemini import installer as gemini
from agents.kits.opencode import installer as opencode

RULE = "rules/security-and-data-safety.md"


class RetiredFilesTests(unittest.TestCase):
    """Runs against every kit that ships several plain files."""

    KITS = {
        "claude-code": (claude, ".claude", RULE),
        "opencode": (opencode, "opencode", RULE),
        "cursor": (cursor, ".cursor", "rules/security-and-data-safety.mdc"),
    }

    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)

    def run_cmd(self, name: str, command: str, home: Path, templates: Path | None = None, **kwargs) -> str:
        module = self.KITS[name][0]
        patches = []
        if templates and hasattr(module, "KIT"):
            patches.append(mock.patch.object(module, "KIT", dataclasses.replace(module.KIT, template_dir=templates)))
        elif templates:
            patches.append(mock.patch.object(module, "_template_dir", return_value=templates))
        out = io.StringIO()
        with redirect_stdout(out):
            for patch in patches:
                patch.start()
            try:
                rc = getattr(module, command)(home=str(home), **kwargs)
            finally:
                for patch in patches:
                    patch.stop()
        self.assertEqual(rc, 0, out.getvalue())
        return out.getvalue()

    def newer_kit(self, name: str, retired_hashes: dict | None = None) -> Path:
        """A copy of the kit's templates that no longer ships the rule."""
        module, _dir, rel = self.KITS[name]
        source = module.KIT.template_dir if hasattr(module, "KIT") else module._template_dir()
        templates = self.tmp / f"templates-{name}"
        shutil.copytree(source, templates)
        (templates / rel).unlink()
        manifest = json.loads((templates / "manifest.json").read_text(encoding="utf-8"))
        manifest["managed_files"].remove(rel)
        if retired_hashes is not None:
            manifest["retired_files"] = retired_hashes
        (templates / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
        return templates

    def each_kit(self):
        for name, (_module, dirname, rel) in self.KITS.items():
            with self.subTest(kit=name):
                home = self.tmp / f"home-{name}"
                home.mkdir()
                self.run_cmd(name, "install", home, yes=True)
                target = home / dirname
                yield name, home, target, target / rel, rel

    def manifest(self, target: Path) -> dict:
        return json.loads((target / core.MANIFEST_FILE).read_text(encoding="utf-8"))

    def forget_hashes(self, target: Path) -> None:
        """Make the install look like one from v1.3.2 or earlier."""
        state = self.manifest(target)
        state.pop("file_hashes")
        (target / core.MANIFEST_FILE).write_text(json.dumps(state), encoding="utf-8")

    def test_unmodified_retired_file_is_removed(self):
        for name, home, target, path, rel in self.each_kit():
            out = self.run_cmd(name, "install", home, self.newer_kit(name), yes=True)
            self.assertFalse(path.exists())
            self.assertIn(f"remove {rel} (no longer in the kit)", out)
            self.assertNotIn(rel, self.manifest(target)["managed_files"])

    def test_dry_run_and_diff_only_report(self):
        for name, home, target, path, rel in self.each_kit():
            templates = self.newer_kit(name)
            before = (target / core.MANIFEST_FILE).read_bytes()
            self.assertIn(f"remove {rel}", self.run_cmd(name, "install", home, templates, dry_run=True, yes=True))
            self.assertIn(f"remove {rel}", self.run_cmd(name, "diff_kit", home, templates))
            self.assertTrue(path.exists())
            self.assertEqual((target / core.MANIFEST_FILE).read_bytes(), before)

    def test_edited_retired_file_is_kept_and_stays_tracked(self):
        for name, home, target, path, rel in self.each_kit():
            path.write_text("mine\n", encoding="utf-8")
            templates = self.newer_kit(name)
            for _ in range(2):
                out = self.run_cmd(name, "install", home, templates, yes=True)
                self.assertIn(f"keep {rel}", out)
                self.assertEqual(path.read_text(encoding="utf-8"), "mine\n")
                self.assertIn(rel, self.manifest(target)["managed_files"])
            self.assertIn(f"kept modified file {rel}", self.run_cmd(name, "uninstall", home, templates, yes=True))
            self.assertTrue(path.exists())

    def test_edited_file_restored_to_the_original_is_removed_later(self):
        for name, home, _target, path, _rel in self.each_kit():
            original = path.read_bytes()
            path.write_text("mine\n", encoding="utf-8")
            templates = self.newer_kit(name)
            self.run_cmd(name, "install", home, templates, yes=True)
            path.write_bytes(original)
            self.run_cmd(name, "install", home, templates, yes=True)
            self.assertFalse(path.exists())

    def test_old_install_without_hashes_uses_the_kits_release_hashes(self):
        for name, home, target, path, rel in self.each_kit():
            self.forget_hashes(target)
            digest = core.text_hash(path)
            out = self.run_cmd(name, "install", home, self.newer_kit(name, {rel: ["0" * 64, digest]}), yes=True)
            self.assertIn(f"remove {rel}", out)
            self.assertFalse(path.exists())

    def test_old_install_without_any_known_hash_keeps_the_file(self):
        for name, home, target, path, rel in self.each_kit():
            self.forget_hashes(target)
            self.assertIn(f"keep {rel}", self.run_cmd(name, "install", home, self.newer_kit(name), yes=True))
            self.assertTrue(path.exists())

    def test_uninstall_after_package_upgrade_removes_the_retired_file(self):
        for name, home, _target, path, rel in self.each_kit():
            self.assertIn(f"removed {rel}", self.run_cmd(name, "uninstall", home, self.newer_kit(name), yes=True))
            self.assertFalse(path.exists())

    def test_reinstall_of_the_same_kit_removes_nothing(self):
        for name, home, target, path, _rel in self.each_kit():
            before = sorted(p for p in target.rglob("*"))
            out = self.run_cmd(name, "install", home, yes=True)
            self.assertNotIn("no longer in the kit", out)
            self.assertEqual(sorted(p for p in target.rglob("*")), before)
            self.assertTrue(path.exists())

    def test_crlf_checkout_still_counts_as_unmodified(self):
        for name, home, _target, path, _rel in self.each_kit():
            path.write_bytes(path.read_bytes().replace(b"\n", b"\r\n"))
            self.run_cmd(name, "install", home, self.newer_kit(name), yes=True)
            self.assertFalse(path.exists())

    def test_hostile_manifest_cannot_reach_outside_the_config_dir(self):
        """`--home <repo>` reads a manifest that may come from someone else's repository."""
        for name, home, target, _path, _rel in self.each_kit():
            victim = home / "victim.txt"
            victim.write_text("precious\n", encoding="utf-8")
            (target / "link").symlink_to(home, target_is_directory=True)
            digest = core.text_hash(victim)
            state = self.manifest(target)
            for rel in ("../victim.txt", str(victim), "link/victim.txt", "rules/../../victim.txt"):
                state["managed_files"].append(rel)
                state["file_hashes"][rel] = digest
            (target / core.MANIFEST_FILE).write_text(json.dumps(state), encoding="utf-8")
            self.run_cmd(name, "install", home, yes=True)
            self.assertTrue(victim.exists())
            (target / core.MANIFEST_FILE).write_text(json.dumps(state), encoding="utf-8")
            self.run_cmd(name, "uninstall", home, yes=True)
            self.assertTrue(victim.exists())

    def test_malformed_manifest_fields_are_ignored(self):
        broken_manifests = (
            {"managed_files": None, "file_hashes": []},
            {"managed_files": [1, None, {}], "file_hashes": {"x": 1}},
            [],
        )
        for name, home, target, path, _rel in self.each_kit():
            for broken in broken_manifests:
                (target / core.MANIFEST_FILE).write_text(json.dumps(broken), encoding="utf-8")
                self.run_cmd(name, "install", home, yes=True)
                self.assertTrue(path.exists())

    def test_case_only_rename_never_removes_the_new_file(self):
        """On macOS both spellings are the same file, so "removing" the old one would delete the new one."""
        for name, home, target, path, rel in self.each_kit():
            state = self.manifest(target)
            old = rel.replace("security-and-data-safety", "Security-And-Data-Safety")
            shutil.copy(path, target / old)  # stands in for the second spelling of one file
            state["managed_files"].append(old)
            state["file_hashes"][old] = core.text_hash(path)
            (target / core.MANIFEST_FILE).write_text(json.dumps(state), encoding="utf-8")
            out = self.run_cmd(name, "install", home, yes=True)
            self.assertNotIn("no longer in the kit", out)
            self.assertTrue((target / old).exists())

    def test_a_file_that_cannot_be_deleted_is_reported_and_retried(self):
        for name, home, target, path, rel in self.each_kit():
            templates = self.newer_kit(name)
            with mock.patch.object(Path, "unlink", side_effect=PermissionError("read-only")):
                out = self.run_cmd(name, "install", home, templates, yes=True)
            self.assertIn(f"could not remove {rel}", out)
            self.assertIn(rel, self.manifest(target)["managed_files"])
            self.assertIn(f"removed {rel}", self.run_cmd(name, "install", home, templates, yes=True))
            self.assertFalse(path.exists())

    def test_symlinked_rules_dir_is_kept_but_a_symlinked_config_dir_is_ours(self):
        for name, home, target, path, rel in self.each_kit():
            templates = self.newer_kit(name)
            elsewhere = self.tmp / f"dotfiles-{name}"
            shutil.move(path.parent, elsewhere)
            path.parent.symlink_to(elsewhere, target_is_directory=True)
            self.assertIn(f"keep {rel}", self.run_cmd(name, "install", home, templates, yes=True))
            self.assertTrue(path.exists())
            path.parent.unlink()
            shutil.move(elsewhere, path.parent)
            shutil.move(target, elsewhere)
            target.symlink_to(elsewhere, target_is_directory=True)
            self.assertIn(f"removed {rel}", self.run_cmd(name, "install", home, templates, yes=True))
            self.assertFalse(path.exists())

    def test_a_directory_in_place_of_the_file_is_kept(self):
        for name, home, _target, path, _rel in self.each_kit():
            path.unlink()
            path.mkdir()
            self.run_cmd(name, "install", home, self.newer_kit(name), yes=True)
            self.assertTrue(path.is_dir())

    def test_settings_files_are_never_treated_as_retired(self):
        for name, settings in (("claude-code", "settings.json"), ("opencode", "opencode.jsonc")):
            home = self.tmp / f"settings-{name}"
            home.mkdir()
            for _ in range(2):  # the second install no longer lists the settings file as changed
                self.assertNotIn(f"{settings} (no longer", self.run_cmd(name, "install", home, yes=True))
            self.assertTrue((home / self.KITS[name][1] / settings).exists())

    def test_emptied_directories_are_pruned(self):
        rel = "skills/vibe-engineering/SKILL.md"
        home = self.tmp / "prune"
        home.mkdir()
        with mock.patch.dict(self.KITS, {"claude-code": (claude, ".claude", rel)}):
            self.run_cmd("claude-code", "install", home, yes=True)
            self.run_cmd("claude-code", "install", home, self.newer_kit("claude-code"), yes=True)
        self.assertFalse((home / ".claude" / "skills").exists())


class RetiredManifestContractTests(unittest.TestCase):
    def test_retired_entries_are_valid_and_not_shipped(self):
        for module in (claude, opencode, cursor, codex, gemini):
            templates = module.KIT.template_dir if hasattr(module, "KIT") else module._template_dir()
            manifest = core.load_manifest(templates)
            for rel, hashes in manifest.get("retired_files", {}).items():
                self.assertNotIn(rel, manifest["managed_files"])
                self.assertTrue(hashes)
                for digest in hashes:
                    self.assertRegex(digest, r"^[0-9a-f]{64}$")

    def test_kits_under_test_are_registered(self):
        for name in RetiredFilesTests.KITS:
            self.assertIn(name, KITS)


if __name__ == "__main__":
    unittest.main()
