"""List every translatable string (tr("...") / N_("...")) in src/tomolux.

Usage:
    python tools/i18n_extract.py            # print the strings as JSON
    python tools/i18n_extract.py --check    # report missing/obsolete entries per catalogue
"""

from __future__ import annotations

import ast
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1] / "src" / "tomolux"


def extract(root: Path = ROOT) -> list[str]:
    found: set[str] = set()
    for path in root.rglob("*.py"):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if (
                isinstance(node, ast.Call)
                and isinstance(node.func, ast.Name)
                and node.func.id in ("tr", "N_")
                and node.args
                and isinstance(node.args[0], ast.Constant)
                and isinstance(node.args[0].value, str)
            ):
                found.add(node.args[0].value)
    return sorted(found)


def check(root: Path = ROOT) -> dict[str, dict[str, list[str]]]:
    keys = set(extract(root))
    report = {}
    for cat in sorted((root / "locales").glob("*.json")):
        data = json.loads(cat.read_text(encoding="utf-8"))
        report[cat.stem] = {
            "missing": sorted(keys - data.keys()),
            "obsolete": sorted(data.keys() - keys),
        }
    return report


if __name__ == "__main__":
    if "--check" in sys.argv:
        rep = check()
        print(json.dumps({k: {kk: len(vv) for kk, vv in v.items()} for k, v in rep.items()}, indent=1))
        sys.exit(1 if any(v["missing"] for v in rep.values()) else 0)
    print(json.dumps(extract(), indent=1, ensure_ascii=False))
