"""Fingerprint of a range of source code that ignores comments, blank lines and spacing.

Ceiling: a small lexer, not a parser, for Python, Go, JavaScript and TypeScript. When it
cannot split a file with confidence it returns None and the caller treats the edit as real.
It never uses Python's own ``tokenize``, whose output differs between Python versions.
"""

from __future__ import annotations

import hashlib
import re
from typing import NamedTuple

HASH_HEX = 12
MAX_CHARS = 1 << 20
MAX_WORK = 4_000_000  # tokens hashed per search

_WORD = re.compile(r"\w+")
_SPACE = re.compile(r"[ \t\f\v\r]+")
_OPERATOR = re.compile(r"[+\-*%&|^<>=!?.:~@$]+")  # kept whole: `a + +b` is not `a ++b`
_LINE_REST = re.compile(r"[^\n]*")
_DOUBLE = re.compile(r'"(?:\\[\s\S]|[^"\\\n])*"')
_SINGLE = re.compile(r"'(?:\\[\s\S]|[^'\\\n])*'")
_GO_RAW = re.compile(r"`[^`]*`")
_GO_DIRECTIVE = re.compile(r"//(?:go:|export |line |\s*\+build )")
_PY_STRING = re.compile(r"[rRbBuUfFtT]{0,2}(\"\"\"|'''|\"|')")
_JS_REGEX = re.compile(r"/(?:\\[^\n]|\[(?:\\[^\n]|[^\]\\\n])*\]|[^/\\\n\[])+/\w*")
_JS_BEFORE_REGEX = frozenset(
    "return typeof case in of delete void throw new else do instanceof yield await".split()
)
_FAMILY = {
    ".py": "py", ".go": "go", ".ts": "js", ".mts": "js", ".cts": "js",
    ".js": "js", ".mjs": "js", ".cjs": "js",
}
NEWLINE = "\n"


class Token(NamedTuple):
    text: str
    line: int
    end: int


class _Doubt(Exception):
    """The text cannot be split with confidence."""


def tokens(path: str, lines: list[str]) -> list[Token] | None:
    """Code tokens of a whole file, or None for an unsupported or doubtful one."""
    suffix = path[path.rfind("."):].lower() if "." in path else ""
    family = _FAMILY.get(suffix)
    text = "\n".join(lines)
    if family is None or len(text) > MAX_CHARS:
        return None
    if family == "go" and re.search(r'import\s+"C"', text):
        return None  # the comment above it is C code
    if suffix in (".js", ".mjs", ".cjs") and re.search(r"</|/>", text):
        return None  # JSX text can hold `//` and quotes
    try:
        return _split(family, text)
    except _Doubt:
        return None


def _split(family: str, text: str) -> list[Token]:
    out: list[Token] = []
    pos, line, size = 0, 1, len(text)
    fresh = True  # at the start of a line

    def add(piece: str) -> None:
        nonlocal pos, line
        end = line + piece.count("\n")
        out.append(Token(piece, line, end))
        pos, line = pos + len(piece), end

    while pos < size:
        char = text[pos]
        if char == "\n":
            if out and out[-1].text != NEWLINE:  # blank and comment-only lines leave no trace
                out.append(Token(NEWLINE, line, line))
            pos, line, fresh = pos + 1, line + 1, True
            continue
        space = _SPACE.match(text, pos)
        if space:
            pos = space.end()
        if family == "py" and fresh and pos < size and text[pos] not in "\n#":
            out.append(Token("indent" + (space.group() if space else ""), line, line))
        fresh = False
        if space:
            continue
        comment = _comment(family, text, pos)
        if comment is not None:
            directive = family == "go" and _GO_DIRECTIVE.match(comment)
            if directive:
                add(comment.rstrip())
                continue
            breaks = comment.count("\n")
            if breaks and out and out[-1].text != NEWLINE:  # ends a statement, as a newline does
                out.append(Token(NEWLINE, line, line))
            pos, line = pos + len(comment), line + breaks
            continue
        literal = _literal(family, text, pos, out)
        if literal is not None:
            add(literal)
            continue
        match = _WORD.match(text, pos) or _OPERATOR.match(text, pos)
        add(match.group() if match else char)
    return out


def _comment(family: str, text: str, pos: int) -> str | None:
    if family == "py":
        if text[pos] != "#":
            return None
        if pos and text[pos - 1] in "\"'":
            raise _Doubt  # maybe inside f"{d["#"]}", which this lexer cannot follow
        return _LINE_REST.match(text, pos).group()
    if text.startswith("//", pos):
        if family == "js" and pos and text[pos - 1] == ":":
            raise _Doubt  # a bare URL: this is not plain JavaScript
        return _LINE_REST.match(text, pos).group()
    if text.startswith("/*", pos):
        end = text.find("*/", pos + 2)
        if end < 0:
            raise _Doubt
        return text[pos : end + 2]
    return None


def _need(match: re.Match | None) -> str:
    if match is None:
        raise _Doubt  # an unterminated literal
    return match.group()


def _literal(family: str, text: str, pos: int, out: list[Token]) -> str | None:
    char = text[pos]
    if family == "py":
        opening = _PY_STRING.match(text, pos)
        if opening is None:
            return None
        quote = opening.group(1)
        if len(quote) == 1:
            body = (_DOUBLE if quote == '"' else _SINGLE).match(text, opening.start(1))
            return text[pos : opening.start(1)] + _need(body)
        at = opening.end()
        while True:
            end = text.find(quote, at)
            if end < 0:
                raise _Doubt
            slashes = end - len(text[at:end].rstrip("\\")) - at
            if slashes % 2 == 0:
                return text[pos : end + 3]
            at = end + 1
    if char == '"':
        return _need(_DOUBLE.match(text, pos))
    if char == "'":
        return _need(_SINGLE.match(text, pos))
    if char == "`":
        return _need(_GO_RAW.match(text, pos)) if family == "go" else text[pos : _template_end(text, pos)]
    if char == "/" and family == "js" and _regex_may_start(out):
        return _need(_JS_REGEX.match(text, pos))
    return None


def _regex_may_start(out: list[Token]) -> bool:
    before = next((t.text for t in reversed(out) if t.text != NEWLINE), None)
    if before is None or before in _JS_BEFORE_REGEX:
        return True
    return before[-1] in "(,=:[!&|?{};+-*%~^<>"


def _template_end(text: str, pos: int) -> int:
    """Index after the template literal at ``pos``, following nested ``${ }`` and literals."""
    stack = ["`"]
    pos += 1
    while pos < len(text):
        char = text[pos]
        if stack[-1] == "`":
            if char == "\\":
                pos += 2
                continue
            if char == "`":
                stack.pop()
                if not stack:
                    return pos + 1
            elif text.startswith("${", pos):
                stack.append("{")
                pos += 1
        elif char in "\"'":
            pos += len(_need((_DOUBLE if char == '"' else _SINGLE).match(text, pos)))
            continue
        elif char in "`{":
            stack.append(char)
        elif char == "}":
            stack.pop()
        pos += 1
    raise _Doubt


def _hash(texts: list[str]) -> str:
    body = "\x1f".join(texts)
    return hashlib.sha256(body.encode("utf-8", "surrogateescape")).hexdigest()[:HASH_HEX]


def digest(toks: list[Token], start: int, end: int) -> str | None:
    """``<token count>:<hash>`` of the code on lines ``start..end``; None when there is none or
    when the range cuts a multi-line literal."""
    inside = [t for t in toks if t.line <= end and t.end >= start]
    if any(t.line < start or t.end > end for t in inside):
        return None
    texts = [t.text for t in inside]
    while texts and texts[-1] == NEWLINE:
        texts.pop()
    while texts and texts[0] == NEWLINE:
        texts.pop(0)
    return f"{len(texts)}:{_hash(texts)}" if texts else None


def find(
    toks: list[Token], wanted: str, within: tuple[int, int] | None = None
) -> list[tuple[int, int]]:
    """(first line, last line) of every run of whole lines whose fingerprint is ``wanted``.

    ``within`` limits the lines searched. An oversized search finds nothing."""
    count, _, code = wanted.partition(":")
    if not re.fullmatch(r"[1-9][0-9]{0,6}", count):
        return []
    length = int(count)
    low, high = within or (1, toks[-1].end if toks else 0)
    starts = [
        i for i in range(len(toks) - length + 1)
        if toks[i].text != NEWLINE and low <= toks[i].line
        and (i == 0 or toks[i - 1].end < toks[i].line)
        and toks[i + length - 1].end <= high
        and (i + length == len(toks) or toks[i + length].text == NEWLINE)
    ]
    if len(starts) * length > MAX_WORK:
        return []
    return [
        (toks[i].line, toks[i + length - 1].end) for i in starts
        if _hash([t.text for t in toks[i : i + length]]) == code
    ]
