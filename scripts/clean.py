"""Remove generated local artifacts. Never touches source or user data.

Usage:
    python scripts/clean.py --dry-run
    python scripts/clean.py
"""
from __future__ import annotations

import argparse
import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

TARGET_DIRS = [
    "__pycache__",
    ".pytest_cache",
    ".ruff_cache",
    ".mypy_cache",
    "build",
    "dist",
    "htmlcov",
]
TARGET_FILES = ["coverage.xml", ".coverage"]


def _is_generated(path: Path) -> bool:
    return path.name in TARGET_DIRS or path.name in TARGET_FILES


def main() -> int:
    parser = argparse.ArgumentParser(description="Remove generated artifacts.")
    parser.add_argument("--dry-run", action="store_true", help="List without deleting.")
    args = parser.parse_args()

    removed = 0
    for path in sorted(ROOT.rglob("*")):
        if not _is_generated(path) or ".local" in path.parts:
            continue
        if path.parent.name == ".git":
            continue
        if args.dry_run:
            print(f"would remove: {path.relative_to(ROOT)}")
            removed += 1
            continue
        if path.is_dir():
            shutil.rmtree(path, ignore_errors=True)
        else:
            path.unlink(missing_ok=True)
        print(f"removed: {path.relative_to(ROOT)}")
        removed += 1

    print(f"{'Would remove' if args.dry_run else 'Removed'} {removed} item(s).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
