"""The wheel must install only the `agents` package, not repo folders like tests/ or scripts/."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

if sys.version_info >= (3, 11):
    import tomllib
else:
    import tomli as tomllib

ROOT = Path(__file__).resolve().parent.parent


class PackagingTests(unittest.TestCase):
    def test_package_discovery_is_limited_to_agents(self) -> None:
        config = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
        self.assertEqual(config["tool"]["setuptools"]["packages"]["find"].get("include"), ["agents*"])


if __name__ == "__main__":
    unittest.main()
