"""An install manifest can come from someone else's repo (`--home <repo>`): it must never name files outside the kit."""

from __future__ import annotations

import io
import json
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

from agents import installer_core as core
from agents.kit_registry import KITS

MANIFEST_DIRS = {
    "claude-code": ".claude",
    "opencode": "opencode",
    "gemini": ".gemini",
    "codex": ".codex",
    "cursor": ".cursor",
    "guardrails": ".vibe-guardrails",
    "wikify": ".vibe-wikify",
    "workflow": ".vibe-workflow",
}


class HostileManifestTests(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name).resolve()
        self.victim = self.tmp / "outside" / "victim.txt"
        self.victim.parent.mkdir()
        self.victim.write_text("precious\n", encoding="utf-8")

    def run_kit(self, name: str, command: str, home: Path) -> str:
        out = io.StringIO()
        with redirect_stdout(out):
            getattr(KITS[name], command)(home=str(home), yes=True)
        return out.getvalue()

    def test_manifest_dirs_are_current(self):
        for name, dirname in MANIFEST_DIRS.items():
            with self.subTest(kit=name):
                home = self.tmp / f"real-{name}"
                for agent in (".claude", ".codex", ".cursor", "opencode", ".config/opencode"):
                    (home / agent).mkdir(parents=True)
                self.run_kit(name, "install", home)
                self.assertTrue((home / dirname / core.MANIFEST_FILE).exists())

    def test_uninstall_never_deletes_outside_the_kit(self):
        for name, dirname in MANIFEST_DIRS.items():
            absolute = str(self.victim)
            for rel in (absolute, "/" + absolute, f".claude/{absolute}", f"claude/{absolute}", "../../outside/victim.txt"):
                with self.subTest(kit=name, rel=rel.replace(absolute, "<victim>")):
                    self.victim.write_text("precious\n", encoding="utf-8")
                    home = self.tmp / f"repo-{name}"
                    (home / dirname).mkdir(parents=True, exist_ok=True)
                    (home / dirname / core.MANIFEST_FILE).write_text(
                        json.dumps({"kit": name, "managed_files": [rel]}), encoding="utf-8"
                    )
                    self.run_kit(name, "uninstall", home)
                    self.assertTrue(self.victim.exists(), "a file outside the kit was deleted")

    def test_loader_drops_unsafe_and_malformed_entries(self):
        path = self.tmp / "m.json"
        entries = ["rules/a.md", "/etc/passwd", "../x", "a/../../x", "a//b", "", "."]
        entries += ["C:\\x", "C:/x", "\\\\host\\x", "a\\..\\..\\x", 3, None]
        path.write_text(json.dumps({"kit": "k", "managed_files": entries}), encoding="utf-8")
        self.assertEqual(core.load_existing_install_manifest(path), {"kit": "k", "managed_files": ["rules/a.md"]})

    def test_loader_survives_malformed_manifests(self):
        path = self.tmp / "m.json"
        for text in ("[]", "3", "null", "{broken"):
            path.write_text(text, encoding="utf-8")
            self.assertIsNone(core.load_existing_install_manifest(path))
        for value in (None, "rules/a.md", {"a": 1}):
            path.write_text(json.dumps({"managed_files": value}), encoding="utf-8")
            self.assertEqual(core.load_existing_install_manifest(path)["managed_files"], [])

    def test_unchanged_check_refuses_to_compare_a_file_with_itself(self):
        self.assertFalse(core.uninstall_unchanged_file(self.victim, self.victim))
        link = self.tmp / "link.txt"
        link.symlink_to(self.victim)
        self.assertFalse(core.uninstall_unchanged_file(self.victim, link))
        self.assertTrue(self.victim.exists())


if __name__ == "__main__":
    unittest.main()
