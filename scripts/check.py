"""Run the local quality gate: lint, tests, byte-compile.

Usage:
    python scripts/check.py
Exit code is non-zero if any step fails.
"""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

STEPS: list[tuple[str, list[str]]] = [
    ("lint", [sys.executable, "-m", "ruff", "check", "."]),
    ("tests", [sys.executable, "-m", "pytest", "-q"]),
    ("compile", [sys.executable, "-m", "compileall", "-q", "src", "scripts"]),
]


def main() -> int:
    failed: list[str] = []
    for name, cmd in STEPS:
        print(f"== {name}: {' '.join(cmd[1:])}", flush=True)
        result = subprocess.run(cmd, cwd=ROOT)
        print(f"   exit {result.returncode}", flush=True)
        if result.returncode != 0:
            failed.append(name)
    if failed:
        print(f"\nFAILED: {', '.join(failed)}")
        return 1
    print("\nAll local checks passed.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
