"""Shared installer primitives for vibe-engineering kits.

This module extracts the duplicated file I/O, manifest, backup, diff,
install, and uninstall logic that is identical across kit installers.
Kit-specific behaviour (settings merge, AGENTS.md markers, binary checks)
stays in the individual kit modules.
"""

from __future__ import annotations

import difflib
import hashlib
import json
import os
import shutil
import subprocess
import tempfile
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterable

MANIFEST_FILE = ".vibe-engineering-manifest.json"


def read_text(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def write_text(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")


def write_text_atomic(path: Path, content: str) -> None:
    """Write via a temp file in the same directory, then os.replace."""
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(content)
        if path.exists():
            os.chmod(tmp, path.stat().st_mode & 0o777)
        os.replace(tmp, path)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise


def timestamp() -> str:
    return datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")


def backup(path: Path, backup_base_dir: Path) -> Path | None:
    if not path.exists():
        return None
    rel = path.relative_to(backup_base_dir)
    backup_path = backup_base_dir / "backups" / "vibe-engineering" / timestamp() / rel
    if backup_path.exists():
        return backup_path
    backup_path.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(path, backup_path)
    return backup_path


def load_manifest(template_dir: Path) -> dict:
    with (template_dir / "manifest.json").open("r", encoding="utf-8") as fh:
        return json.load(fh)


def target_files(template_dir: Path, target_dir: Path, manifest: dict) -> list[tuple[Path, Path, str]]:
    files: list[tuple[Path, Path, str]] = []
    for rel in manifest["managed_files"]:
        files.append((template_dir / rel, target_dir / rel, rel))
    return files


def text_hash(path: Path) -> str:
    """SHA-256 of the file's text, with newlines normalised so a CRLF copy hashes the same."""
    return hashlib.sha256(read_text(path).encode("utf-8")).hexdigest()


def manifest_state(kit_name: str, managed_files: Iterable[str], file_hashes: dict[str, str] | None = None) -> dict:
    """The install manifest. *file_hashes* later proves which files the user has not edited."""
    state = {
        "tool": "vibe-engineering",
        "kit": kit_name,
        "installed_at": datetime.now(timezone.utc).isoformat(),
        "managed_files": sorted(managed_files),
        "notes": "Only files listed here are managed by vibe. Uninstall removes unchanged managed files and leaves modified files in place.",
    }
    if file_hashes is not None:
        state["file_hashes"] = dict(sorted(file_hashes.items()))
    return state


def _is_safe_rel(rel: object) -> bool:
    """True for a plain relative path such as "rules/a.md": not absolute, no "..", no drive or backslash."""
    return (
        isinstance(rel, str)
        and "\\" not in rel
        and ":" not in rel
        and all(part not in {"", ".", ".."} for part in rel.split("/"))
    )


def load_existing_install_manifest(manifest_path: Path) -> dict | None:
    """Load an install manifest, dropping managed files that point outside the kit.

    With ``--home <repo>`` the manifest may come from someone else's repository, and uninstall
    deletes what it lists, so its paths are untrusted input.
    """
    if not manifest_path.exists():
        return None
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except ValueError:
        return None
    if not isinstance(manifest, dict):
        return None
    if "managed_files" in manifest:
        files = manifest["managed_files"]
        manifest["managed_files"] = [rel for rel in files if _is_safe_rel(rel)] if isinstance(files, list) else []
    return manifest


def resolve_home(home: str | None) -> Path:
    return Path(home).expanduser() if home else Path.home()


def prune_empty_dirs(*dirs: Path) -> None:
    """rmdir each dir in order (deepest first), stopping at the first missing or non-empty one."""
    for directory in dirs:
        try:
            directory.rmdir()
        except OSError:
            return


def confirm(prompt: str, yes: bool) -> bool:
    """Ask y/N; non-interactive stdin (EOF) counts as no."""
    if yes:
        return True
    try:
        answer = input(f"{prompt} [y/N] ").strip().lower()
    except EOFError:
        return False
    return answer in {"y", "yes"}


def report_binary(binary: str, missing_message: str) -> bool:
    """Print where *binary* lives and its version; return False when unusable."""
    found = shutil.which(binary)
    if not found:
        print(missing_message)
        return False
    print(f"{binary}: {found}")
    try:
        result = subprocess.run([found, "--version"], check=False, text=True, capture_output=True, timeout=10)
    except Exception as exc:  # pragma: no cover - environment dependent
        print(f"{binary} version check failed: {exc}")
        return False
    print(f"{binary} version: {(result.stdout or result.stderr).strip()}")
    return True


def report_manifest(manifest: dict | None) -> None:
    if manifest:
        print(f"manifest: installed kit={manifest.get('kit')} files={len(manifest.get('managed_files', []))}")
    else:
        print("manifest: not installed")


@dataclass(frozen=True)
class Change:
    """One planned action on a copy-style managed file."""

    kind: str  # "create" | "update" | "unchanged"
    rel: str
    src: Path
    dst: Path

    def describe(self) -> str:
        return f"{self.kind} {self.rel}"


def plan_copy_files(target_files_list: list[tuple[Path, Path, str]]) -> list[Change]:
    """Classify each managed file against what is installed. Reads only; never writes."""
    plan: list[Change] = []
    for src, dst, rel in target_files_list:
        if not dst.exists():
            kind = "create"
        elif read_text(src) != read_text(dst):
            kind = "update"
        else:
            kind = "unchanged"
        plan.append(Change(kind, rel, src, dst))
    return plan


def planned_changes_copy_style(target_files_list: list[tuple[Path, Path, str]]) -> list[str]:
    """Return planned-change descriptions for copy-style managed files."""
    return [change.describe() for change in plan_copy_files(target_files_list)]


def apply_copy_plan(plan: list[Change], backup_base_dir: Path) -> None:
    """Execute a plan from plan_copy_files, backing up any existing destination first."""
    for change in plan:
        if change.kind == "unchanged":
            continue
        # Back up whatever is there now, not what the plan saw: a file may have
        # appeared while the user was confirming. backup() ignores missing paths.
        backup(change.dst, backup_base_dir)
        write_text(change.dst, read_text(change.src))
        print(f"installed {change.rel}")


def install_copy_style_file(src: Path, dst: Path, backup_base_dir: Path) -> bool:
    """Install a copy-style managed file.

    Returns *True* when the file was written or updated, *False* when it was
    already identical and left untouched.
    """
    content = read_text(src)
    if dst.exists() and read_text(dst) == content:
        return False
    if dst.exists():
        backup(dst, backup_base_dir)
    write_text(dst, content)
    return True


def uninstall_unchanged_file(src: Path, dst: Path) -> bool:
    """Remove a copy-style managed file if it is still identical to the template.

    Returns *True* when the file was removed, *False* when it was kept
    (either because it does not exist or because it was modified).
    """
    if not dst.exists():
        return False
    # An absolute or linked path can make src and dst the same file, which always "matches".
    if src.exists() and not os.path.samefile(src, dst) and read_text(src) == read_text(dst):
        dst.unlink()
        return True
    return False


def is_unmodified(rel: str, target_dir: Path, installed: dict, template_manifest: dict) -> bool:
    """True when the file at *rel* is provably what some release of the kit wrote.

    Proof is the hash recorded at install time, or for installs from v1.3.2 and earlier, which
    recorded none, a hash listed under ``retired_files`` in the kit's own manifest.
    """
    path = target_dir / rel
    root = target_dir.resolve()
    # A symlinked directory can lead out of the config dir; what lies there is not ours to delete.
    if not path.is_file() or root not in (path.parent.resolve(), *path.parent.resolve().parents):
        return False
    hashes = installed.get("file_hashes")
    known = [hashes.get(rel)] if isinstance(hashes, dict) else []
    known += template_manifest.get("retired_files", {}).get(rel, [])
    try:
        return text_hash(path) in known
    except (OSError, UnicodeDecodeError):
        return False


def uninstall_managed_file(src: Path, rel: str, target_dir: Path, installed: dict, template_manifest: dict) -> bool:
    """Remove a managed file that matches the current template or is provably unmodified."""
    if uninstall_unchanged_file(src, target_dir / rel):
        return True
    if is_unmodified(rel, target_dir, installed, template_manifest):
        (target_dir / rel).unlink()
        return True
    return False


@dataclass(frozen=True)
class RetiredFile:
    """An installed file that the current kit no longer ships."""

    rel: str
    removable: bool

    def describe(self) -> str:
        if self.removable:
            return f"remove {self.rel} (no longer in the kit)"
        return f"keep {self.rel} (no longer in the kit, but edited or not verifiable; your agent may still load it)"


def find_retired_files(
    target_dir: Path, installed: dict | None, template_manifest: dict, ignore: Iterable[str] = ()
) -> list[RetiredFile]:
    """Files the installed manifest lists and the kit has since dropped. Reads only; never writes.

    *ignore* names merged files, such as settings, that are never deleted.
    """
    if not installed:
        return []
    # casefold: on macOS and Windows a case-only rename is the same file, which must survive.
    current = {rel.casefold() for rel in (*template_manifest["managed_files"], *ignore)}
    return [
        RetiredFile(rel, is_unmodified(rel, target_dir, installed, template_manifest))
        for rel in installed.get("managed_files", [])
        if rel.casefold() not in current and (target_dir / rel).exists()
    ]


def remove_retired_files(target_dir: Path, retired: list[RetiredFile]) -> list[str]:
    """Delete the removable ones and prune directories they emptied; return the rels that were kept."""
    kept = [item.rel for item in retired if not item.removable]
    for item in retired:
        if item.removable:
            try:
                (target_dir / item.rel).unlink()
            except OSError as exc:
                # Not worth failing the install; it stays tracked, so the next install retries.
                print(f"could not remove {item.rel} ({exc.strerror or exc}); your agent may still load it")
                kept.append(item.rel)
                continue
            prune_empty_dirs(*[target_dir / parent for parent in Path(item.rel).parents if parent != Path(".")])
            print(f"removed {item.rel}")
    return kept


def write_install_manifest(
    manifest_path: Path,
    kit_name: str,
    managed: Iterable[str],
    hashed: Iterable[str],
    installed: dict | None,
    kept: Iterable[str] = (),
    extra: dict | None = None,
) -> None:
    """Write the manifest with a hash per plain file; *kept* retired files stay tracked with their old hash."""
    target_dir = manifest_path.parent
    hashes = {rel: text_hash(target_dir / rel) for rel in hashed}
    old = (installed or {}).get("file_hashes")
    if isinstance(old, dict):
        hashes.update({rel: old[rel] for rel in kept if isinstance(old.get(rel), str)})
    state = {**manifest_state(kit_name, {*managed, *kept}, hashes), **(extra or {})}
    write_text(manifest_path, json.dumps(state, indent=2) + "\n")


def diff_copy_style(src: Path, dst: Path, rel: str) -> bool:
    """Print a unified diff for a copy-style managed file.

    Returns *True* when the files differ, *False* when they are identical.
    """
    src_text = read_text(src).splitlines(keepends=True)
    dst_text = read_text(dst).splitlines(keepends=True) if dst.exists() else []
    if src_text == dst_text:
        return False
    print(f"--- {rel} (installed)")
    print(f"+++ {rel} (kit)")
    print("".join(difflib.unified_diff(dst_text, src_text, fromfile=f"installed/{rel}", tofile=f"kit/{rel}")), end="")
    return True


@dataclass(frozen=True)
class CopyKit:
    """Declarative description of a kit that only copies managed files."""

    kit_name: str
    label: str  # human name used in prompts, e.g. "Codex CLI"
    template_dir: Path
    target_subdir: str  # directory under home, e.g. ".codex"
    binary: str
    missing_binary_message: str
    renamed_binary: str = ""  # the tool's newer command name; doctor accepts either
    missing_binary_is_failure: bool = True
    ensure_subdir: str = ""  # created on install (relative to the target dir)
    extra_doctor_dirs: tuple[tuple[str, str], ...] = ()  # (label, subdir) lines
    default_target_notice: str | None = None  # printed when installing to the real home's target dir


def _print_default_target_notice(kit: CopyKit, target_dir: Path) -> None:
    """Print the kit's notice when *target_dir* is the default one under the real home."""
    if kit.default_target_notice and target_dir.resolve() == (Path.home() / kit.target_subdir).resolve():
        print(kit.default_target_notice)


def _copy_kit_files(kit: CopyKit, home: str | None) -> tuple[Path, Path, list[tuple[Path, Path, str]]]:
    home_path = resolve_home(home)
    target_dir = home_path / kit.target_subdir
    files = target_files(kit.template_dir, target_dir, load_manifest(kit.template_dir))
    return home_path, target_dir, files


def copy_kit_install(kit: CopyKit, home: str | None = None, dry_run: bool = False, yes: bool = False) -> int:
    _home, target_dir, files = _copy_kit_files(kit, home)
    _print_default_target_notice(kit, target_dir)
    plan = plan_copy_files(files)
    manifest_path = target_dir / MANIFEST_FILE
    installed = load_existing_install_manifest(manifest_path)
    template_manifest = load_manifest(kit.template_dir)
    retired = find_retired_files(target_dir, installed, template_manifest)
    for change in [*(c.describe() for c in plan), *(r.describe() for r in retired), f"write {MANIFEST_FILE}"]:
        print(change)
    if dry_run:
        print("dry run: no files written")
        return 0
    if not confirm(f"Install/update the {kit.label} kit?", yes=yes):
        print("aborted")
        return 1

    (target_dir / kit.ensure_subdir).mkdir(parents=True, exist_ok=True)
    apply_copy_plan(plan, target_dir)

    # Look again: a file may have been edited while the user was confirming.
    kept = remove_retired_files(target_dir, find_retired_files(target_dir, installed, template_manifest))
    managed = [change.rel for change in plan]
    write_install_manifest(manifest_path, kit.kit_name, managed, managed, installed, kept)
    print(f"wrote {manifest_path}")
    return 0


def copy_kit_diff(kit: CopyKit, home: str | None = None) -> int:
    _home, target_dir, files = _copy_kit_files(kit, home)
    installed = load_existing_install_manifest(target_dir / MANIFEST_FILE)
    retired = find_retired_files(target_dir, installed, load_manifest(kit.template_dir))
    pending = [change for change in plan_copy_files(files) if change.kind != "unchanged"]
    for change in pending:
        diff_copy_style(change.src, change.dst, change.rel)
    for item in retired:
        print(item.describe())
    if not pending and not retired:
        print("managed files match kit templates")
    return 0


def copy_kit_doctor(kit: CopyKit, home: str | None = None) -> int:
    home_path, target_dir, files = _copy_kit_files(kit, home)
    print(f"home: {home_path}")
    print(f"{kit.kit_name} dir: {target_dir}")
    for label, subdir in kit.extra_doctor_dirs:
        print(f"{label}: {target_dir / subdir}")
    _print_default_target_notice(kit, target_dir)
    installed = [name for name in (kit.renamed_binary, kit.binary) if name and shutil.which(name)]
    binary_ok = any([report_binary(name, kit.missing_binary_message) for name in installed or [kit.binary]])
    ok = binary_ok or not kit.missing_binary_is_failure

    report_manifest(load_existing_install_manifest(target_dir / MANIFEST_FILE))

    missing_templates = [rel for src, _dst, rel in files if not src.exists()]
    if missing_templates:
        ok = False
        for rel in missing_templates:
            print(f"missing template: {rel}")
    else:
        print("templates: ok")
    return 0 if ok else 1


def copy_kit_uninstall(kit: CopyKit, home: str | None = None, dry_run: bool = False, yes: bool = False) -> int:
    _home, target_dir, _files = _copy_kit_files(kit, home)
    manifest_path = target_dir / MANIFEST_FILE
    manifest = load_existing_install_manifest(manifest_path)
    if not manifest:
        print(f"no {MANIFEST_FILE} found; nothing to uninstall")
        return 0
    template_manifest = load_manifest(kit.template_dir)
    rels = manifest.get("managed_files", [])
    for rel in rels:
        print(f"remove if unchanged {rel}")
    print(f"remove {MANIFEST_FILE}")
    if dry_run:
        print("dry run: no files removed")
        return 0
    if not confirm(f"Uninstall managed {kit.label} kit files?", yes=yes):
        print("aborted")
        return 1

    removed = 0
    for rel in rels:
        src = kit.template_dir / rel
        dst = target_dir / rel
        if not dst.exists():
            continue
        if uninstall_managed_file(src, rel, target_dir, manifest, template_manifest):
            removed += 1
            print(f"removed {rel}")
        else:
            print(f"kept modified file {rel}")
    if manifest_path.exists():
        manifest_path.unlink()
    print(f"removed {removed} files")
    return 0
