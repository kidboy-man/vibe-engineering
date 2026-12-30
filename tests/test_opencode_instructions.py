"""The OpenCode kit registers its rules in `instructions` without touching a user's own list."""

from __future__ import annotations

import io
import json
import os
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

from agents.kits.opencode import rule_instructions
from agents.kits.opencode.installer import doctor, install, uninstall


class OpenCodeInstructionsTests(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = tmp.name
        self.config = Path(tmp.name) / "opencode"
        self.settings = self.config / "opencode.jsonc"
        self.entry = (self.config / "rules" / "*.md").as_posix()

    def run_cmd(self, fn, **kwargs) -> str:
        out = io.StringIO()
        with redirect_stdout(out):
            self.last_rc = fn(home=self.home, **kwargs)
        return out.getvalue()

    def write(self, name: str, data) -> None:
        self.config.mkdir(exist_ok=True)
        (self.config / name).write_text(data if isinstance(data, str) else json.dumps(data), encoding="utf-8")

    def read(self) -> dict:
        return json.loads(self.settings.read_text(encoding="utf-8"))

    def test_install_adds_entry_when_no_instructions_exist(self):
        self.write("opencode.jsonc", {"model": "x/y"})
        out = self.run_cmd(install, yes=True)
        self.assertEqual(self.read()["instructions"], [self.entry])
        self.assertEqual(self.read()["model"], "x/y")
        self.assertIn(f"add {self.entry} to opencode.jsonc instructions", out)

    def test_dry_run_reports_entry_and_writes_nothing(self):
        out = self.run_cmd(install, dry_run=True, yes=True)
        self.assertIn(f"add {self.entry} to opencode.jsonc instructions", out)
        self.assertFalse(self.config.exists())

    def test_existing_instructions_are_kept_with_a_warning(self):
        for name in ("opencode.jsonc", "opencode.json", "config.json"):
            for value in (["mine.md"], [], "not-a-list"):
                with self.subTest(name=name, value=value), tempfile.TemporaryDirectory() as home:
                    self.home, self.config = home, Path(home) / "opencode"
                    self.settings = self.config / "opencode.jsonc"
                    self.write(name, {"instructions": value})
                    out = self.run_cmd(install, yes=True)
                    self.assertEqual(self.last_rc, 0)
                    self.assertIn("warning:", out)
                    self.assertIn(name, out)
                    self.assertEqual(json.loads((self.config / name).read_text())["instructions"], value)
                    if name != "opencode.jsonc":
                        self.assertNotIn("instructions", self.read())

    def test_unreadable_sibling_config_blocks_the_entry(self):
        self.write("opencode.json", "{ broken")
        out = self.run_cmd(install, yes=True)
        self.assertIn("warning:", out)
        self.assertNotIn("instructions", self.read())

    def test_user_entries_that_cover_the_rules_do_not_warn(self):
        self.write("opencode.jsonc", {"instructions": ["mine.md", self.entry]})
        self.assertNotIn("warning:", self.run_cmd(install, yes=True))
        self.run_cmd(uninstall, yes=True)
        self.assertEqual(self.read()["instructions"], ["mine.md", self.entry], "the kit did not add it")

    def test_no_settings_skips_entry_and_warns(self):
        out = self.run_cmd(install, yes=True, merge_settings=False)
        self.assertFalse(self.settings.exists())
        self.assertIn("warning:", out)

    def test_reinstall_is_idempotent_and_uninstall_still_owns_the_entry(self):
        self.run_cmd(install, yes=True)
        before = self.settings.read_bytes()
        out = self.run_cmd(install, yes=True)
        self.assertNotIn("warning:", out)
        self.assertEqual(self.settings.read_bytes(), before)
        self.assertFalse((self.config / "backups").exists())
        self.run_cmd(uninstall, yes=True)
        self.assertNotIn("instructions", self.read())
        self.assertIn("$schema", self.read())

    def test_uninstall_keeps_entries_the_user_added(self):
        self.run_cmd(install, yes=True)
        data = self.read()
        data["instructions"].append("mine.md")
        self.write("opencode.jsonc", data)
        out = self.run_cmd(uninstall, dry_run=True, yes=True)
        self.assertIn(f"remove {self.entry} from opencode.jsonc instructions", out)
        self.assertEqual(self.read(), data)
        self.run_cmd(uninstall, yes=True)
        self.assertEqual(self.read()["instructions"], ["mine.md"])

    def test_uninstall_survives_invalid_settings(self):
        self.run_cmd(install, yes=True)
        self.write("opencode.jsonc", "{ broken")
        self.run_cmd(uninstall, yes=True)
        self.assertEqual(self.last_rc, 0)
        self.assertEqual(self.settings.read_text(), "{ broken")

    def test_doctor_reports_whether_rules_load(self):
        self.run_cmd(install, yes=True)
        self.assertIn("rules: loaded through opencode.jsonc instructions", self.run_cmd(doctor))
        self.write("opencode.jsonc", {})
        self.assertIn("warning:", self.run_cmd(doctor))

    def test_entry_uses_tilde_only_under_the_real_home(self):
        with mock.patch.object(Path, "home", return_value=Path("/home/u")):
            self.assertEqual(rule_instructions.entry_for(Path("/home/u/.config/opencode")), "~/.config/opencode/rules/*.md")
            self.assertEqual(rule_instructions.entry_for(Path("/xdg/opencode")), "/xdg/opencode/rules/*.md")

    def test_tilde_entry_counts_as_loaded(self):
        with mock.patch.dict(os.environ, {"HOME": self.home, "USERPROFILE": self.home}):
            self.write("opencode.jsonc", {"instructions": ["~/opencode/rules/*.md"]})
            self.assertNotIn("warning:", self.run_cmd(install, yes=True))


if __name__ == "__main__":
    unittest.main()
