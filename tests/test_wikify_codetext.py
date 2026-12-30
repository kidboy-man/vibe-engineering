"""Code fingerprints: comments, blank lines and spacing do not count; everything else does."""

import time
import unittest

from agents.wikify import codetext

GO = 'func Retry(n int) error {\n\tfor i := 0; i < n; i++ {\n\t\tsend("http://x/a", `raw // text`)\n\t}\n\treturn nil\n}\n'
PY = 'def retry(n):\n    for i in range(n):\n        send("http://x/#a")\n    return False\n'
TS = "export function retry(n: number) {\n  const re = /[/*\"']+/g;\n  return `a ${n + 1} // ${`in ${n}`}`;\n}\n"
SOURCES = {"a.go": GO, "a.py": PY, "a.ts": TS}


def digest(path, text):
    lines = text.rstrip("\n").split("\n")
    toks = codetext.tokens(path, lines)
    return None if toks is None else codetext.digest(toks, 1, len(lines))


class SameCodeTests(unittest.TestCase):
    def same(self, path, before, after):
        self.assertIsNotNone(digest(path, before))
        self.assertEqual(digest(path, before), digest(path, after))

    def test_comments_do_not_count(self):
        self.same("a.go", GO, GO.replace("\tfor", "\t// loop, don't \"stop\"\n\tfor"))
        self.same("a.go", GO, GO.replace("return nil", "return nil // done"))
        self.same("a.go", GO, GO.replace("n int", "n /* tries */ int"))
        self.same("a.py", PY, PY.replace("    for", "# it's a loop\n    for"))
        self.same("a.py", PY, PY.replace("return False", "return False  # no"))
        self.same("a.ts", TS, TS.replace("  return", "  /* don't\n   * stop */\n  return"))
        self.same("a.ts", TS, TS.replace("+/g;", "+/g; // it's"))

    def test_blank_lines_and_spacing_do_not_count(self):
        for path, text in SOURCES.items():
            self.same(path, text, text.replace("return", "return ", 1))
            self.same(path, text, text.replace("\n", "  \n", 1))
        self.same("a.go", GO, GO.replace("\treturn", "\n\n\treturn"))
        self.same("a.go", GO, GO.replace("\t", "    ").replace("(n int)", "( n  int )"))
        self.same("a.py", PY, PY.replace("    return", "\n    return"))


class DifferentCodeTests(unittest.TestCase):
    def differs(self, path, before, after):
        self.assertNotEqual(before, after)
        self.assertIsNotNone(digest(path, before))
        self.assertNotEqual(digest(path, before), digest(path, after))

    def test_real_edits_count(self):
        self.differs("a.go", GO, GO.replace("i := 0", "i := 1"))
        self.differs("a.go", GO, GO.replace("i < n", "i <= n"))
        self.differs("a.go", GO, GO.replace("Retry", "Resend"))
        self.differs("a.py", PY, PY.replace("False", "True"))
        self.differs("a.ts", TS, TS.replace("n + 1", "n + 2"))

    def test_text_that_only_looks_like_a_comment_counts(self):
        self.differs("a.go", GO, GO.replace("//x/a", "//x/b"))
        self.differs("a.go", GO, GO.replace("raw // text", "raw // other"))
        self.differs("a.py", PY, PY.replace("#a", "#b"))
        self.differs("a.ts", TS, TS.replace("} // $", "} // !$"))
        self.differs("a.ts", TS, TS.replace("in ${n}", "at ${n}"))
        self.differs("a.ts", TS, TS.replace("[/*", "[/+*"))

    def test_commenting_code_out_counts(self):
        self.differs("a.go", GO, GO.replace("\t\tsend", "\t\t// send"))
        self.differs("a.py", PY, PY.replace("    return", "    # return"))

    def test_spacing_inside_strings_counts(self):
        self.differs("a.py", 'x = "a b"\n', 'x = "a  b"\n')
        self.differs("a.go", "x := `a\n\nb`\n", "x := `a\nb`\n")
        self.differs("a.py", 'x = """a # b"""\n', 'x = """a # c"""\n')

    def test_python_indentation_counts(self):
        self.differs("a.py", PY, PY.replace("    return", "        return"))

    def test_line_breaks_count_because_go_and_js_end_statements_there(self):
        self.differs("a.ts", "return x\n", "return\nx\n")
        self.differs("a.ts", "return /* a */ x\n", "return /* a\n */ x\n")

    def test_operators_are_not_split_or_joined(self):
        self.differs("a.ts", "a + +b\n", "a ++b\n")
        self.differs("a.go", "a & &b\n", "a && b\n")

    def test_go_directives_are_code(self):
        self.differs("a.go", "//go:embed a.txt\nvar s string\n", "//go:embed b.txt\nvar s string\n")
        self.differs("a.go", "// +build linux\npackage a\n", "// +build darwin\npackage a\n")


class RefusalTests(unittest.TestCase):
    """When the text cannot be split with confidence there is no fingerprint, so an edit stays `changed`."""

    def test_unknown_languages_and_doubtful_files(self):
        for path, text in {
            "a.rb": "x = 1 # c\n",
            "a.tsx": "const x = 1\n",
            "a.js": "const x = <p>see // here</p>\n",
            "b.js": "const x = y => z\n// http:\nfoo: http://x\n",
            "a.go": 'x := "open\n',
            "b.go": "/* open\n",
            "c.go": '/* int f(); */\nimport "C"\n',
            "a.py": 'x = """open\n',
            "b.py": 'x = f"{d["#"]}"\n',
            "a.ts": "const x = `open ${a\n",
        }.items():
            with self.subTest(path=path, text=text):
                self.assertIsNone(digest(path, text))

    def test_a_range_without_code_has_no_fingerprint(self):
        lines = ["# only", "# comments", "x = 1"]
        self.assertIsNone(codetext.digest(codetext.tokens("a.py", lines), 1, 2))

    def test_a_range_that_cuts_a_string_in_half_has_no_fingerprint(self):
        lines = ['x = """a', "b", 'c"""', "y = 1"]
        toks = codetext.tokens("a.py", lines)
        self.assertIsNone(codetext.digest(toks, 1, 2))
        self.assertIsNone(codetext.digest(toks, 2, 4))
        self.assertIsNotNone(codetext.digest(toks, 1, 3))

    def test_oversized_files_are_skipped(self):
        self.assertIsNone(codetext.tokens("a.py", ["x" * (codetext.MAX_CHARS + 1)]))


class WindowTests(unittest.TestCase):
    def test_finds_the_block_after_it_moved_and_grew_a_comment(self):
        old = PY.rstrip("\n").split("\n")
        want = codetext.digest(codetext.tokens("a.py", old), 1, 4)
        new = ["import os", "", *old[:2], "        # why", *old[2:], "", "x = 1"]
        toks = codetext.tokens("a.py", new)
        self.assertEqual(codetext.find(toks, want), [(3, 7)])
        self.assertEqual(codetext.find(toks, want, within=(1, 6)), [])

    def test_reports_every_twin(self):
        old = PY.rstrip("\n").split("\n")
        want = codetext.digest(codetext.tokens("a.py", old), 1, 4)
        toks = codetext.tokens("a.py", old + [""] + old)
        self.assertEqual(codetext.find(toks, want), [(1, 4), (6, 9)])

    def test_a_malformed_fingerprint_finds_nothing(self):
        toks = codetext.tokens("a.py", ["x = 1"])
        for bad in ("", "x", "0:abc", "-1:abc", "9" * 40 + ":a", "1"):
            self.assertEqual(codetext.find(toks, bad), [])


class HostileInputTests(unittest.TestCase):
    def test_repeated_openers_stay_linear(self):
        size = codetext.MAX_CHARS // 8
        for path in ("a.go", "a.py", "a.ts"):
            for unit in ("a b ", "=/[", '"', "`${", "'\\", "/*", "\n", "(", "#\"", '""" ', "=/a"):
                start = time.perf_counter()
                codetext.tokens(path, (unit * (size // len(unit))).split("\n"))
                self.assertLess(time.perf_counter() - start, 5, (path, unit))


if __name__ == "__main__":
    unittest.main()
