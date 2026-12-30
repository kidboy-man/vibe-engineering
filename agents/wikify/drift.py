"""Drift classification of wiki citations against HEAD.

Ceiling: structural only (hashes of the cited lines and of their code), never semantic.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass, replace
from pathlib import Path

from agents.secret_policies import is_secret_path

from agents.wikify import agentmap, citations, codetext, docs_inventory, gitview, state
from agents.wikify.citations import CONTROL_FILES, Citation, walk_wiki
from agents.wikify.state import WIKI_DIR

HASH_HEX = 12
MAX_WINDOW_WORK = 4_000_000  # line visits per search; bounds relocation on huge cited ranges


def range_hash(lines: list[str], start: int, end: int) -> str:
    """First 12 hex of sha256 over lines ``start..end`` (1-based, inclusive)."""
    body = "\n".join(lines[start - 1 : end])
    return hashlib.sha256(body.encode("utf-8", "surrogateescape")).hexdigest()[:HASH_HEX]


def key_of(page: str, path: str, start: int, end: int, symbol: str | None) -> str:
    return f"{page}|{path}:{start}-{end}|{symbol or ''}"


def citation_key(page: str, cite: Citation) -> str:
    """State key of a citation; it embeds the range, so ``reanchor`` must re-key."""
    return key_of(page, cite.path, cite.start, cite.end, cite.symbol)


def finding_key(f: "Finding", moved: bool = False) -> str:
    """State key of the citation a finding is about (``moved``: at its new range)."""
    if moved:
        return key_of(f.page, f.path, f.new_start, f.new_end, f.symbol)
    return key_of(f.page, f.path, f.start, f.end, f.symbol)


def find_windows(
    lines: list[str], length: int, digest: str, anchor: str | None = None
) -> list[int] | None:
    """1-based starts of every ``length``-line window whose hash is ``digest``.

    With ``anchor`` only windows containing a line with that text are tried
    (the cited symbol must still be inside the range). ``None`` when the work
    would exceed ``MAX_WINDOW_WORK`` line visits: the caller cannot relocate.
    """
    last = len(lines) - length  # last 0-based start
    if length < 1 or last < 0:
        return []
    if anchor is None:
        starts = range(last + 1)
    else:
        found: set[int] = set()
        for i, line in enumerate(lines):
            if anchor in line:
                found.update(range(max(0, i - length + 1), min(i, last) + 1))
        starts = sorted(found)
    if len(starts) * length > MAX_WINDOW_WORK:
        return None
    return [s + 1 for s in starts if range_hash(lines, s + 1, s + length) == digest]


def read_pages(root: Path, at_head: bool) -> dict[str, str]:
    """Page (relative to docs/wiki) -> text, from the work tree or from HEAD.

    HEAD mode reads committed blobs only, so a dirty tree cannot change the
    verdict for what is being pushed. Control files, non-markdown files,
    symlinks and non-UTF-8 pages are skipped; ``verify`` reports those.
    """
    root = Path(root)
    pages: dict[str, str] = {}
    if at_head:
        listing = gitview.ls_tree_files(root, WIKI_DIR)
        if listing is None:  # an empty wiki and a failed listing must not look alike
            raise RuntimeError("git ls-tree failed")
        for path in listing:
            rel = path[len(WIKI_DIR):]
            if rel.lower().endswith(".md") and rel not in CONTROL_FILES:
                text = gitview.show_head_strict(root, path)
                if text is not None:
                    pages[rel] = text
        return pages
    for rel, path in walk_wiki(root)[1]:
        try:
            pages[rel] = path.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            continue
    return pages


def read_state(root: Path, at_head: bool) -> dict:
    return state.load_head(root) if at_head else state.load(root)


def page_citations(rel: str, text: str) -> list[Citation]:
    """Citations that make claims, as ``verify`` sees them (human blocks, map lines and
    generated pages excluded)."""
    if rel == "index.md":
        text = agentmap.strip_map(text)
    elif docs_inventory.is_generated(text):
        return []
    return citations.parse(text)[0]


def head_lines(root: Path, path: str, cache: dict[str, list[str] | None]) -> list[str] | None:
    """Lines of ``path`` at HEAD as citations count them; cached per run."""
    if path not in cache:
        content = (
            gitview.show_head(root, path) if citations._shape_error(path) is None else None
        )
        cache[path] = None if content is None else citations.split_lines(content)
    return cache[path]


def moved_hashes(root: Path, pages: dict[str, str], st: dict) -> dict[str, str]:
    """Stored hashes of citations whose line numbers are out of date. ``mark`` keeps these so a plain re-mark
    cannot bless the old line numbers as the new baseline."""
    tracked = gitview.regular_tracked(Path(root))
    if tracked is None:
        return {}
    done = classify(root, pages, st, tracked, load_ignore(root, at_head=False), st["covered"])
    keys = (finding_key(f) for f in done.findings if f.healable)
    return {key: st["citations"][key] for key in keys if key in st["citations"]}


def baseline(
    root: Path, pages: dict[str, str], st: dict, keep: dict[str, str] | None = None
) -> tuple[dict[str, str], dict[str, str]]:
    """State ``citations`` map (key -> range hash) and ``code`` map (range hash -> code
    fingerprint) for every citation of ``pages`` whose range is in bounds at HEAD. Out-of-range
    citations are left out (``verify`` rejects them). Hashes in ``keep`` win over freshly
    computed ones, with the fingerprint ``st`` has for them."""
    root = Path(root)
    cache: dict[str, list[str] | None] = {}
    toks: dict[str, list[codetext.Token] | None] = {}
    out: dict[str, str] = {}
    code: dict[str, str] = {}
    for rel, text in sorted(pages.items()):
        for cite in page_citations(rel, text):
            lines = head_lines(root, cite.path, cache)
            if lines is not None and 1 <= cite.start <= cite.end <= len(lines):
                key = citation_key(rel, cite)
                kept = (keep or {}).get(key)
                out[key] = kept or range_hash(lines, cite.start, cite.end)
                if kept:
                    fingerprint = st["code"].get(kept)
                else:
                    if cite.path not in toks:
                        toks[cite.path] = codetext.tokens(cite.path, lines)
                    found = toks[cite.path]
                    fingerprint = found and codetext.digest(found, cite.start, cite.end)
                if fingerprint:
                    code[out[key]] = fingerprint
    return out, code


@dataclass(frozen=True)
class Finding:
    page: str
    line: int
    category: str  # moved | changed | missing | cosmetic
    path: str
    start: int
    end: int
    symbol: str | None
    reason: str = ""
    new_start: int | None = None
    new_end: int | None = None
    commits: tuple[str, ...] = ()
    candidates: tuple[int, ...] = ()  # ambiguous relocation: every window start that matched

    @property
    def healable(self) -> bool:
        """The cited code is intact and only the citation's line numbers are out of date."""
        return self.new_start is not None and (self.new_start, self.new_end) != (self.start, self.end)


@dataclass
class Classification:
    findings: list[Finding]
    unhashed: list[tuple[str, Citation]]  # citations with no stored range hash


def _blocked(cite: Citation, ignore: list[str]) -> str | None:
    """Why ``cite`` may not be checked at all, mirroring ``citations._check``."""
    if len(cite.path) > citations.MAX_CITE_PATH:
        return "path too long"
    bad = citations._shape_error(cite.path)
    if bad:
        return bad
    if cite.path.startswith(WIKI_DIR):
        return f"cites the wiki itself ({cite.path})"
    if is_secret_path(cite.path):
        return f"secret path {cite.path}"
    if citations.is_ignored(cite.path, ignore):
        return f"ignored path {cite.path}"
    return None


def map_range(
    hunks: list[tuple[int, int, int, int]], start: int, end: int
) -> int | None:
    """New start of old lines ``start..end`` after ``hunks``, or None when a hunk edits them.

    A hunk that replaces or deletes any of the lines, or inserts between two of them, edits the
    range; hunks wholly above it only shift it; hunks below it do nothing."""
    offset = 0
    for old_start, old_count, _, new_count in hunks:
        if old_count == 0:  # pure insertion after old line ``old_start``
            if start <= old_start < end:
                return None
            if old_start < start:
                offset += new_count
        else:
            last = old_start + old_count - 1
            if old_start <= end and last >= start:
                return None
            if last < start:
                offset += new_count - old_count
    return start + offset


def _stretch(hunks: list[tuple[int, int, int, int]], start: int, end: int) -> tuple[int, int]:
    """Where old lines ``start..end`` lie after ``hunks``, edits inside the range included. A hunk
    that also covers lines outside the range widens the result to all of its new lines."""
    low, high = start, end
    for old_start, old_count, new_start, new_count in hunks:
        last = old_start + max(old_count, 1) - 1
        grown = new_count - old_count
        if old_count == 0:
            if old_start < start:
                low, high = low + grown, high + grown
            elif old_start < end:
                high += grown
        elif last < start:
            low, high = low + grown, high + grown
        elif old_start <= end:
            if old_start < start:
                low = new_start
            high = new_start + new_count - 1 if last > end else high + grown
    return low, high


def _recorded_at(root: Path, base: str, cite: Citation, digest: str) -> bool:
    """Whether ``digest`` is the cited range at ``base``. Not so for a hash that ``mark`` or
    ``reanchor`` carried over from an earlier commit."""
    text = gitview.show_commit(root, base, cite.path)
    return text is not None and range_hash(citations.split_lines(text), cite.start, cite.end) == digest


def _cosmetic_range(
    cite: Citation, lines: list[str], wanted: str | None,
    hunks: list[tuple[int, int, int, int]] | None,
) -> tuple[int, int] | None:
    """New range of a citation whose code is intact, only comments or spacing differ; else None.

    With ``hunks`` only the place git maps the range to counts, so an identical block elsewhere
    cannot excuse a real edit. Without them the code must occur exactly once in the file."""
    toks = codetext.tokens(cite.path, lines) if wanted else None
    if not toks:
        return None
    within = None if hunks is None else _stretch(hunks, cite.start, cite.end)
    if within and codetext.digest(toks, *within) == wanted:
        found = [within]
    else:
        found = codetext.find(toks, wanted, within)
    if len(found) != 1:
        return None
    start, end = found[0]
    if cite.symbol and cite.symbol not in "\n".join(lines[start - 1 : end]):
        return None
    return start, end


def _classify_one(
    cite: Citation, lines: list[str], digest: str | None,
    hunks: list[tuple[int, int, int, int]] | None = None,
) -> tuple[str, str, int | None, tuple[int, ...]] | None:
    """(category, reason, new start, ambiguous candidates) or None when the citation is clean."""
    length = cite.end - cite.start + 1
    in_bounds = 1 <= cite.start <= cite.end <= len(lines)

    def symbol_in_file() -> bool:
        return cite.symbol is None or any(cite.symbol in ln for ln in lines)

    if digest is None:
        if not symbol_in_file():
            return "missing", f"symbol `{cite.symbol}` not found in {cite.path}", None, ()
        if in_bounds and (
            cite.symbol is None or cite.symbol in "\n".join(lines[cite.start - 1 : cite.end])
        ):
            return None
        return "changed", "no range hash yet; cannot prove the cited body moved unchanged", None, ()
    if in_bounds and range_hash(lines, cite.start, cite.end) == digest:
        return None
    if hunks is not None:  # git's diff of the recorded commit settles moved versus edited
        mapped = map_range(hunks, cite.start, cite.end)
        if mapped is None:
            if not symbol_in_file():
                return "missing", f"symbol `{cite.symbol}` not found in {cite.path}", None, ()
            return "changed", "cited lines were edited", None, ()
        if 1 <= mapped <= mapped + length - 1 <= len(lines) and range_hash(
            lines, mapped, mapped + length - 1
        ) == digest:
            return "moved", "", mapped, ()  # no search needed, whatever twins exist
    windows = find_windows(lines, length, digest, anchor=cite.symbol)
    if windows is None:
        return "changed", "cited range too large to relocate", None, ()
    if len(windows) == 1:
        return "moved", "", windows[0], ()
    if len(windows) > 1:
        return "changed", f"ambiguous: {len(windows)} matches", None, tuple(windows)
    if not symbol_in_file():
        return "missing", f"symbol `{cite.symbol}` not found in {cite.path}", None, ()
    return "changed", "cited body changed", None, ()


def classify(
    root: Path,
    pages: dict[str, str],
    st: dict,
    tracked: set[str],
    ignore: list[str],
    base: str | None = None,
) -> Classification:
    """Classify every citation of ``pages`` against the HEAD content of the cited files.

    With ``base`` (``covered``: the HEAD the hashes were recorded at; unusable after a rebase or
    squash, when the diff simply fails and the hash windows decide) git's diff tells an edited range from
    a moved one, so a twin block elsewhere cannot be mistaken for the cited one."""
    root = Path(root)
    cache: dict[str, list[str] | None] = {}
    hunk_cache: dict[str, list[tuple[int, int, int, int]] | None] = {}
    hashes = st.get("citations", {})
    code = st.get("code", {})
    result = Classification([], [])
    for rel, text in sorted(pages.items()):
        cites = page_citations(rel, text)
        if len(cites) > citations.MAX_CITATIONS:
            result.findings.append(
                Finding(rel, 1, "changed", "", 0, 0, None, f"too many citations (limit {citations.MAX_CITATIONS})")
            )
            continue
        for cite in cites:
            def found(category, reason, new_start=None, candidates=()):
                length = cite.end - cite.start
                result.findings.append(Finding(
                    rel, cite.line, category, cite.path, cite.start, cite.end, cite.symbol, reason,
                    new_start, None if new_start is None else new_start + length,
                    candidates=candidates,
                ))
            blocked = _blocked(cite, ignore)
            if blocked:
                found("missing", blocked)
                continue
            lines = head_lines(root, cite.path, cache) if cite.path in tracked else None
            if lines is None:
                found("missing", f"{cite.path} not tracked at HEAD")
                continue
            digest = hashes.get(citation_key(rel, cite))
            if digest is None:
                result.unhashed.append((rel, cite))
            if base and cite.path not in hunk_cache:
                hunk_cache[cite.path] = gitview.diff_hunks(root, base, cite.path)
            verdict = _classify_one(cite, lines, digest, hunk_cache.get(cite.path))
            if verdict and digest and verdict[0] in ("changed", "missing"):
                hunks = hunk_cache.get(cite.path)
                if hunks is not None and not _recorded_at(root, base, cite, digest):
                    hunks = None  # the hash is older than ``base``: its diff says nothing here
                kept = _cosmetic_range(cite, lines, code.get(digest), hunks)
                if kept:
                    result.findings.append(Finding(
                        rel, cite.line, "cosmetic", cite.path, cite.start, cite.end, cite.symbol,
                        "only comments or spacing changed", *kept,
                    ))
                    continue
            if verdict:
                found(*verdict)
    result.findings = _resolve_by_shift(result.findings)
    return result


def _resolve_by_shift(findings: list[Finding]) -> list[Finding]:
    """Heal an ambiguous relocation when the same file's nearest unambiguous moved citations
    (above and below it) prove the shift: a candidate sitting exactly at start + that shift is
    the block that moved. Anything less certain stays ``changed``."""
    shifts: dict[str, list[tuple[int, int]]] = {}
    for f in findings:
        if f.category == "moved":
            shifts.setdefault(f.path, []).append((f.start, f.new_start - f.start))
    out: list[Finding] = []
    for f in findings:
        if f.category != "changed" or not f.candidates or f.path not in shifts:
            out.append(f)
            continue
        above = max((s for s in shifts[f.path] if s[0] < f.start), default=None)
        below = min((s for s in shifts[f.path] if s[0] > f.start), default=None)
        deltas = {ref[1] for ref in (above, below) if ref}
        # both neighbours must agree: a conflicting one means the block could have moved either way
        hits = {f.start + d for d in deltas if len(deltas) == 1 and f.start + d in f.candidates}
        if len(hits) == 1:
            new = hits.pop()
            out.append(replace(
                f, category="moved", reason="", new_start=new, new_end=new + (f.end - f.start),
                candidates=(),
            ))
        else:
            out.append(f)
    return out


MAX_COMMITS_SHOWN = 5


def load_ignore(root: Path, at_head: bool) -> list[str]:
    """``.wikifyignore`` globs from the work tree or, in HEAD mode, from the commit."""
    if at_head:
        return citations.globs_from_text(gitview.show_head(Path(root), citations.IGNORE_REL))
    return citations.load_ignore(root)


def touched_since(root: Path, base: str) -> dict[str, list[str]] | None:
    """Path -> short hashes (newest first) of commits in ``base..HEAD`` that touched it."""
    commits = gitview.log_names_since(Path(root), base)
    if commits is None:
        return None
    touched: dict[str, list[str]] = {}
    for short, names in commits:
        for name in names:
            touched.setdefault(name, []).append(short)
    return touched


def attribute(findings: list[Finding], touched: dict[str, list[str]]) -> list[Finding]:
    """Findings with the commits that touched their cited path attached."""
    return [
        replace(f, commits=tuple(touched.get(f.path, ())[:MAX_COMMITS_SHOWN])) for f in findings
    ]


def uncovered_areas(
    changed: list[str], pages: dict[str, str], tracked: set[str], ignore: list[str]
) -> list[dict]:
    """Contexts with changed code that no page cites anything inside (warn-only)."""
    from agents.wikify import plan  # local import: plan pulls in the docs inventory

    cited = {c.path for rel, text in pages.items() for c in page_citations(rel, text)}
    alive = sorted(p for p in changed if p in tracked and plan._keep(p, ignore))
    areas: list[dict] = []
    for area in plan._contexts(alive):
        if any(path.startswith(area + "/") for path in cited):
            continue
        files = [p for p in alive if p.startswith(area + "/")]
        areas.append({"area": area, "files": files[:MAX_COMMITS_SHOWN * 2]})
    return areas
