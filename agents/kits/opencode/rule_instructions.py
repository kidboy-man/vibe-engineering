"""Decide how the kit's rules get into OpenCode's `instructions` setting.

OpenCode does not read the rules/ directory by itself, so the files must be listed in
`instructions`. That list belongs to the user: the kit adds its entry only when no global
config file sets the key. The files are checked together because `instructions` in
opencode.jsonc replaces the list in opencode.json instead of extending it.
"""

from __future__ import annotations

import fnmatch
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable

from agents import installer_core as core
from agents.merge_strategies import parse_jsonc

SETTINGS_FILE = "opencode.jsonc"
# Lowest to highest precedence.
CONFIG_FILES = ("config.json", "opencode.json", SETTINGS_FILE)
MANIFEST_KEY = "instructions_entry"

ADD = "add"
LOADED = "loaded"
BLOCKED = "blocked"


@dataclass(frozen=True)
class RulesStatus:
    action: str  # ADD, LOADED or BLOCKED
    entry: str
    source: str = ""  # config file that decided a LOADED or BLOCKED result

    def warning(self) -> str:
        reason = f"{self.source} already sets instructions or cannot be read" if self.source else "instructions is not set"
        return (
            f"warning: OpenCode will not load the kit's rules because {reason}. "
            f'To load them, add "{self.entry}" to instructions'
        )


def entry_for(config_dir: Path) -> str:
    """The glob for the kit's rules; `~/` form under the real home so dotfiles stay portable."""
    pattern = config_dir / "rules" / "*.md"
    try:
        return "~/" + pattern.relative_to(Path.home()).as_posix()
    except ValueError:
        return Path(os.path.abspath(pattern)).as_posix()


def _covers(instructions: object, rule_paths: Iterable[Path]) -> bool:
    if not isinstance(instructions, list):
        return False
    patterns = [os.path.expanduser(item) for item in instructions if isinstance(item, str)]
    return all(
        any(fnmatch.fnmatch(Path(os.path.abspath(path)).as_posix(), pattern) for pattern in patterns)
        for path in rule_paths
    )


def status(config_dir: Path, rule_paths: Iterable[Path]) -> RulesStatus:
    entry = entry_for(config_dir)
    deciding: tuple[str, object] | None = None
    for name in CONFIG_FILES:
        path = config_dir / name
        if not path.exists():
            continue
        try:
            data = parse_jsonc(core.read_text(path))
        except ValueError:
            return RulesStatus(BLOCKED, entry, name)
        if isinstance(data, dict) and "instructions" in data:
            deciding = (name, data["instructions"])
    if deciding is None:
        return RulesStatus(ADD, entry)
    name, instructions = deciding
    return RulesStatus(LOADED if _covers(instructions, rule_paths) else BLOCKED, entry, name)


def without_entry(settings: dict, entry: str) -> dict | None:
    """Settings minus *entry* (and minus an emptied list), or None when there is nothing to remove."""
    instructions = settings.get("instructions")
    if not isinstance(instructions, list) or entry not in instructions:
        return None
    remaining = [item for item in instructions if item != entry]
    result = {key: value for key, value in settings.items() if key != "instructions"}
    if remaining:
        result["instructions"] = remaining
    return result
