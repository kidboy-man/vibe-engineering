"""An edit that only touches comments or spacing is reported, but is not drift."""

import json
from unittest import mock

from agents.wikify import check_cmd, commands, drift, gitview, reanchor, state
from tests.test_wikify_state import git
from tests.wikify_drift_helpers import SVC, DriftCase, quiet, svc_source


def edited(old="", new="", **kwargs):
    text = svc_source(**kwargs)
    assert old in text
    return text.replace(old, new, 1)


COMMENT = edited("    x += 3\n", "    # why three\n    x += 3\n")
SPACING = edited("x += 3", "x  +=  3  ")
REAL = edited("x += 3", "x += 4")


class CosmeticCase(DriftCase):
    def data(self, ci=False):
        rc, text = quiet(check_cmd.cmd_check, self.root, ci=ci, as_json=True)
        return rc, json.loads(text)

    def lose_history(self):
        """As after a squash or rebase: the recorded commit is gone, only the hashes are left."""
        st = state.load(self.root)
        state.save(self.root, "0" * 40, citations=st["citations"])
        git(self.root, "add", "--", "docs/wiki")
        git(self.root, "commit", "-q", "-m", "docs(wiki): history lost")

    def page_text(self):
        return (self.root / "docs/wiki/svc.md").read_text()

    def only(self, category):
        for ci in (False, True):
            rc, data = self.data(ci)
            got = [f["category"] for f in data["drift"] + data["moved"] + data["cosmetic"]]
            self.assertEqual(got, [category])
            self.assertEqual(rc, 1 if category == "changed" else 0)
        return (data["drift"] + data["moved"] + data["cosmetic"])[0]


class ClassifyTests(CosmeticCase):
    def test_comment_and_spacing_edits_are_cosmetic(self):
        for text, end in ((COMMENT, 21), (SPACING, 20)):
            for lost in (False, True):
                with self.subTest(end=end, lost=lost):
                    self.write_code(svc_source() + f"# reset {end} {lost}\n")
                    self.assertEqual(quiet(commands.cmd_mark, self.root)[0], 0)
                    git(self.root, "commit", "-qam", "docs(wiki): mark")
                    if lost:
                        self.lose_history()
                    self.write_code(text)
                    found = self.only("cosmetic")
                    self.assertEqual((found["new_start"], found["new_end"]), (10, end))

    def test_real_edits_are_still_changed(self):
        self.write_code(REAL)
        self.only("changed")

    def test_a_real_edit_next_to_a_comment_edit_is_changed(self):
        self.write_code(COMMENT.replace("x += 7", "x += 70"))
        self.only("changed")

    def test_a_real_edit_without_history_is_changed(self):
        self.lose_history()
        self.write_code(REAL)
        self.only("changed")

    def test_a_cosmetic_edit_below_new_lines_gets_the_new_range(self):
        self.write_code("# shift\n" * 4 + COMMENT)
        found = self.only("cosmetic")
        self.assertEqual((found["new_start"], found["new_end"]), (14, 25))

    def test_an_edited_block_is_not_excused_by_an_identical_twin(self):
        twin = "\n".join(svc_source().split("\n")[9:20])
        self.write_code(REAL + "# copy\n" + twin.replace("x += 5", "x  += 5") + "\n")
        self.only("changed")

    def test_unsupported_files_keep_the_old_verdict(self):
        self.write_code("def handle\n  1 # one\nend\n", rel="app/a.rb")
        self.page("Ruby (src: app/a.rb:1-3 `handle`)\n")
        git(self.root, "add", "-A")
        git(self.root, "commit", "-q", "-m", "ruby")
        self.assertEqual(quiet(commands.cmd_mark, self.root)[0], 0)
        git(self.root, "commit", "-qam", "docs(wiki): mark")
        self.write_code("def handle\n  1 # two\nend\n", rel="app/a.rb")
        self.only("changed")

    def test_a_baseline_from_an_older_version_keeps_the_old_verdict(self):
        path = self.root / state.STATE_REL
        data = json.loads(path.read_text())
        del data["code"]
        path.write_text(json.dumps(data))
        git(self.root, "commit", "-qam", "docs(wiki): old state")
        self.write_code(COMMENT)
        self.only("changed")

    def test_a_symbol_left_only_in_a_removed_comment_is_not_cosmetic(self):
        self.write_code("def f():\n    # Marker\n    return 1\n", rel="app/m.py")
        self.page("M (src: app/m.py:1-3 `Marker`)\n")
        git(self.root, "add", "-A")
        git(self.root, "commit", "-q", "-m", "marker")
        self.assertEqual(quiet(commands.cmd_mark, self.root)[0], 0)
        git(self.root, "commit", "-qam", "docs(wiki): mark")
        self.write_code("def f():\n    return 1\n", rel="app/m.py")
        self.assertEqual(self.data()[1]["counts"]["missing"], 1)


class OutputTests(CosmeticCase):
    def test_it_is_listed_and_never_hidden(self):
        self.write_code(COMMENT)
        rc, text = quiet(check_cmd.cmd_check, self.root)
        self.assertEqual(rc, 0)
        self.assertIn("comments or spacing only", text)
        self.assertIn("svc.md:1: app/svc.py:10-20 -> 10-21", text)
        self.assertIn("vibe wikify mark --reanchor", text)
        self.assertIn("cosmetic svc.md:1", quiet(check_cmd.cmd_check, self.root, True)[1])
        rc, text = quiet(check_cmd.cmd_sync, self.root)
        self.assertEqual(rc, 0)
        self.assertRegex(text, r"1\. cosmetic\s+svc\.md:1")
        self.assertEqual(self.data()[1]["counts"]["cosmetic"], 1)


class HealTests(CosmeticCase):
    def test_reanchor_follows_the_new_range_and_mark_accepts_it(self):
        self.write_code("# shift\n" * 4 + COMMENT)
        rc, _ = quiet(reanchor.cmd_reanchor, self.root, True)
        self.assertEqual(rc, 0)
        self.assertIn("app/svc.py:14-25", self.page_text())
        self.assertEqual(self.data()[1]["counts"]["cosmetic"], 1)  # accepting it is mark's job
        self.assertEqual(quiet(commands.cmd_mark, self.root)[0], 0)
        self.assertEqual(self.data()[1]["counts"]["cosmetic"], 0)

    def test_an_edit_that_keeps_the_range_needs_no_reanchor(self):
        self.write_code(SPACING)
        rc, text = quiet(reanchor.cmd_reanchor, self.root, True)
        self.assertEqual((rc, "nothing to re-anchor" in text), (0, True))
        self.assertEqual(quiet(commands.cmd_mark, self.root)[0], 0)
        self.assertEqual(self.data()[1]["counts"]["cosmetic"], 0)

    def test_a_plain_mark_does_not_bless_a_range_that_now_ends_too_early(self):
        self.write_code(COMMENT)
        rc, text = quiet(commands.cmd_mark, self.root)
        self.assertEqual(rc, 0)
        self.assertIn("moved", text)
        found = self.data()[1]["cosmetic"][0]
        self.assertEqual((found["start"], found["end"], found["new_end"]), (10, 20, 21))
        git(self.root, "add", "-A")
        git(self.root, "commit", "-q", "-m", "docs(wiki): mark")
        self.write_code(COMMENT.replace("x += 7", "x += 70"))
        self.only("changed")  # the kept fingerprint still sees a later real edit

    def test_marking_twice_writes_the_same_file(self):
        path = self.root / state.STATE_REL
        quiet(commands.cmd_mark, self.root)
        first = path.read_text()
        quiet(commands.cmd_mark, self.root)
        self.assertEqual(path.read_text(), first)


class StateTests(CosmeticCase):
    def test_fingerprints_are_keyed_by_the_range_hash_only(self):
        st = state.load(self.root)
        self.assertEqual(list(st["code"]), list(st["citations"].values()))
        self.assertRegex(next(iter(st["code"].values())), r"^\d+:[0-9a-f]{12}$")

    def test_fingerprints_of_dropped_citations_are_removed(self):
        self.page("# Nothing cited\n")
        git(self.root, "commit", "-qam", "drop")
        self.assertEqual(quiet(commands.cmd_mark, self.root)[0], 0)
        self.assertEqual(state.load(self.root)["code"], {})

    def test_a_clean_check_never_runs_the_lexer(self):
        with mock.patch.object(drift.codetext, "tokens", side_effect=AssertionError):
            self.assertEqual(self.data()[0], 0)
        self.assertIsNotNone(gitview.head(self.root))
