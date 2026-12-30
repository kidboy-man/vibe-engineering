import json
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from agents.wikify import gitview, state

STATE = "docs/wiki/.wikify.json"


def git(root, *args):
    return subprocess.run(
        ["git", "-c", "user.name=t", "-c", "user.email=t@t", "-c", "commit.gpgsign=false", *args],
        cwd=root, check=True, capture_output=True, text=True,
    ).stdout.strip()


class RepoCase(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        git(self.root, "init", "-q", "-b", "main")

    def commit(self, rel, content="x\n", msg="c"):
        p = self.root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(content)
        git(self.root, "add", rel)
        git(self.root, "commit", "-q", "-m", msg)

    def mark(self):
        state.save(self.root, gitview.head(self.root))
        git(self.root, "add", STATE)
        git(self.root, "commit", "-q", "-m", "mark")


class StateTests(RepoCase):
    def test_empty_repo(self):
        self.assertIsNone(gitview.head(self.root))
        self.assertTrue(state.is_fresh(self.root))
        self.assertIsNone(state.base(self.root))
        self.assertEqual(gitview.tracked_files(self.root), [])
        self.assertIsNone(gitview.show_head(self.root, "a"))

    def test_docs_only_after_mark_is_fresh(self):
        self.commit("src/a.py")
        self.mark()
        self.commit("docs/wiki/x.md")
        self.assertTrue(state.is_fresh(self.root))

    def test_code_after_mark_is_stale(self):
        self.commit("src/a.py")
        self.mark()
        self.commit("src/b.py")
        self.assertFalse(state.is_fresh(self.root))

    def test_untracked_state_is_stale(self):
        self.commit("src/a.py")
        state.save(self.root, gitview.head(self.root))
        self.assertIsNone(state.base(self.root))
        self.assertFalse(state.is_fresh(self.root))

    def test_history_rewrite_amend(self):
        self.commit("src/a.py")
        self.commit("src/b.py")
        self.mark()
        self.commit("docs/wiki/x.md")
        git(self.root, "rebase", "-q", "--root", "--exec", "git -c commit.gpgsign=false commit --amend -q --no-edit --reset-author")
        self.assertTrue(state.is_fresh(self.root))

    def test_history_rewrite_squash(self):
        self.commit("src/a.py")
        self.commit("src/b.py")
        self.commit("src/c.py")
        git(self.root, "reset", "-q", "--soft", "HEAD~2")
        git(self.root, "commit", "-q", "-m", "squash")
        self.mark()
        self.commit("docs/wiki/x.md")
        self.assertTrue(state.is_fresh(self.root))

    def test_squash_merge_needs_one_remark(self):
        """Documented limitation (R18): a squash merge folds code and the state
        file into one mixed commit, so the wiki reads stale until one more
        mark + docs-only commit. The hook must agree at every step."""
        from tests.test_wikify_hook import bash, guard

        def fresh():
            got = state.is_fresh(self.root)
            self.assertEqual(guard.decide(bash("git push", self.root)) is None, got)
            return got

        self.commit("src/a.py")
        self.mark()
        git(self.root, "checkout", "-q", "-b", "feat")
        self.commit("src/b.py")
        self.mark()
        self.commit("docs/wiki/x.md")
        self.assertTrue(fresh())
        git(self.root, "checkout", "-q", "main")
        git(self.root, "merge", "-q", "--squash", "feat")
        git(self.root, "commit", "-q", "-m", "feat (squashed)")
        self.assertFalse(fresh())
        self.mark()
        self.assertTrue(fresh())
        self.commit("docs/wiki/y.md")
        self.assertTrue(fresh())

    def test_corrupt_state_defaults(self):
        p = self.root / STATE
        p.parent.mkdir(parents=True)
        default = state._default()
        for bad in ("[]", '{"covered": 5}', "not json", '"s"', '{"covered": ["a"]}'):
            p.write_text(bad)
            self.assertEqual(state.load(self.root), default, bad)
        self.assertEqual(state.load(self.root / "nope"), default)

    def test_load_valid(self):
        state.save(self.root, "abc")
        self.assertEqual(state.load(self.root), {**state._default(), "covered": "abc"})

    def test_loop_proof(self):
        self.commit("src/a.py")
        self.mark()
        self.commit("src/b.py")
        self.assertFalse(state.is_fresh(self.root))
        self.mark()
        self.assertTrue(state.is_fresh(self.root))

    def test_save_differs_per_head(self):
        self.commit("src/a.py")
        state.save(self.root, gitview.head(self.root))
        first = (self.root / STATE).read_text()
        self.commit("src/b.py")
        state.save(self.root, gitview.head(self.root))
        self.assertNotEqual(first, (self.root / STATE).read_text())

    def test_every_git_call_has_timeout_and_timeout_failsafe(self):
        self.commit("src/a.py")
        real = subprocess.run
        seen = []

        def spy(*a, **kw):
            seen.append(kw.get("timeout"))
            return real(*a, **kw)

        with mock.patch.object(gitview.subprocess, "run", spy):
            gitview.head(self.root)
            gitview.tracked_files(self.root)
            gitview.changed_since(self.root, "HEAD")
            state.is_fresh(self.root)
        self.assertTrue(seen)
        self.assertTrue(all(t == 10 for t in seen))

        boom = subprocess.TimeoutExpired(["git"], 10)
        with mock.patch.object(gitview.subprocess, "run", side_effect=boom):
            self.assertEqual(gitview.run_git(self.root, "status").returncode, 124)
            self.assertIsNone(gitview.head(self.root))
            self.assertIsNone(gitview.changed_since(self.root, "x"))
            self.assertEqual(gitview.tracked_files(self.root), [])

    def test_base_commit_mixing_code_is_stale(self):
        (self.root / "src").mkdir()
        (self.root / "src/a.py").write_text("x")
        state.save(self.root, None)
        git(self.root, "add", "src/a.py", STATE)
        git(self.root, "commit", "-q", "-m", "mixed")
        self.assertFalse(state.is_fresh(self.root))

    def test_base_commit_docs_only_root_is_fresh(self):
        state.save(self.root, None)
        git(self.root, "add", STATE)
        git(self.root, "commit", "-q", "-m", "root")
        self.assertTrue(state.is_fresh(self.root))

    def test_deleted_since_and_changed_since(self):
        self.commit("src/a.py")
        base = gitview.head(self.root)
        git(self.root, "rm", "-q", "src/a.py")
        git(self.root, "commit", "-q", "-m", "rm")
        self.assertEqual(gitview.deleted_since(self.root, base), ["src/a.py"])
        self.assertEqual(gitview.changed_since(self.root, base), ["src/a.py"])
        self.assertIsNone(gitview.changed_since(self.root, "deadbeef"))
        self.assertEqual(gitview.repo_root(self.root), self.root.resolve())
        self.assertIsNone(gitview.repo_root("/"))

    def test_show_head_binary_does_not_raise(self):
        p = self.root / "img.png"
        p.write_bytes(b"\x89PNG\xff\xfe\x00\x80")
        git(self.root, "add", "img.png")
        git(self.root, "commit", "-q", "-m", "bin")
        self.assertIsInstance(gitview.show_head(self.root, "img.png"), str)

    def test_non_ascii_paths(self):
        self.commit("src/ü.py")
        self.mark()
        self.commit("docs/wiki/é.md")
        self.assertEqual(
            sorted(gitview.tracked_files(self.root)),
            sorted(["src/ü.py", "docs/wiki/é.md", STATE]),
        )
        self.assertTrue(state.is_fresh(self.root))


class AtomicWriteTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)

    def test_exclusive_never_overwrites_and_leaves_no_temp_file(self):
        from agents.wikify import atomic
        target = self.dir / "page.md"
        atomic.write_atomic(target, "first", exclusive=True)
        with self.assertRaises(FileExistsError):
            atomic.write_atomic(target, "second", exclusive=True)
        self.assertEqual(target.read_text(), "first")
        self.assertEqual([p.name for p in self.dir.iterdir()], ["page.md"])

    def test_plain_write_replaces(self):
        from agents.wikify import atomic
        target = self.dir / "page.md"
        atomic.write_atomic(target, "first")
        atomic.write_atomic(target, "second")
        self.assertEqual(target.read_text(), "second")

    def test_a_stale_temp_file_from_a_recycled_pid_does_not_block(self):
        import os
        from agents.wikify import atomic
        (self.dir / f".page.md.{os.getpid()}.tmp").write_text("stale")
        atomic.write_atomic(self.dir / "page.md", "ok", exclusive=True)
        self.assertEqual((self.dir / "page.md").read_text(), "ok")


class StateKeysTests(RepoCase):
    def write_raw(self, payload):
        path = self.root / STATE
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(payload), encoding="utf-8")

    def test_defaults_when_absent(self):
        self.assertEqual(
            state.load(self.root),
            {"version": 1, "covered": None, "citations": {}, "imported": {}, "imported_mode": "editable", "code": {}},
        )

    def test_new_keys_load(self):
        self.write_raw({
            "version": 1, "covered": "abc", "imported_mode": "frozen",
            "citations": {"p|a.py:1-2|f": "0123456789ab"}, "imported": {"specs/x.md": "0123456789abcdef"},
        })
        loaded = state.load(self.root)
        self.assertEqual(loaded["imported_mode"], "frozen")
        self.assertEqual(loaded["citations"], {"p|a.py:1-2|f": "0123456789ab"})
        self.assertEqual(loaded["imported"], {"specs/x.md": "0123456789abcdef"})

    def test_mistyped_values_fall_back(self):
        self.write_raw({"imported_mode": "bogus", "citations": ["x"], "imported": {"p": 3}})
        loaded = state.load(self.root)
        self.assertEqual(loaded["imported_mode"], "editable")
        self.assertEqual(loaded["citations"], {})
        self.assertEqual(loaded["imported"], {})

    def test_save_preserves_existing_keys_and_unknown_ones(self):
        self.write_raw({
            "version": 1, "covered": "old", "imported_mode": "frozen", "future": {"k": 1},
            "citations": {"k": "v"}, "imported": {"p": "h"},
        })
        state.save(self.root, "new")
        data = json.loads((self.root / STATE).read_text())
        self.assertEqual(data["covered"], "new")
        self.assertEqual(data["imported_mode"], "frozen")
        self.assertEqual(data["future"], {"k": 1})
        self.assertEqual(data["citations"], {"k": "v"})
        self.assertEqual(data["imported"], {"p": "h"})

    def test_save_replaces_maps_when_given(self):
        state.save(self.root, "a", citations={"k": "v"}, imported={"p": "h"})
        state.save(self.root, "b", citations={"k2": "v2"})
        data = json.loads((self.root / STATE).read_text())
        self.assertEqual(data["citations"], {"k2": "v2"})
        self.assertEqual(data["imported"], {"p": "h"})

    def test_output_is_sorted_one_key_per_line_and_version_one(self):
        state.save(self.root, "a", citations={"b": "2", "a": "1"})
        text = (self.root / STATE).read_text()
        self.assertEqual(json.loads(text)["version"], 1)
        self.assertLess(text.index('"a": "1"'), text.index('"b": "2"'))
        self.assertIn('\n    "a": "1",\n', text)

    def test_save_refuses_to_rewrite_an_unparseable_state_file(self):
        path = self.root / STATE
        path.parent.mkdir(parents=True, exist_ok=True)
        conflict = '<<<<<<< ours\n{"imported": {"a.md": "x"}}\n=======\n{}\n>>>>>>> theirs\n'
        path.write_text(conflict)
        with self.assertRaises(state.UnsafeWikiPath):
            state.save(self.root, "abc")
        self.assertEqual(path.read_text(), conflict)

    def test_save_keeps_old_minimal_shape_when_unused(self):
        state.save(self.root, "a")
        data = json.loads((self.root / STATE).read_text())
        self.assertEqual(data, {"version": 1, "covered": "a"})


if __name__ == "__main__":
    unittest.main()
