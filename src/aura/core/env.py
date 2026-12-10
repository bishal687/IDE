"""Minimal local ``.env`` loader (standard library only).

The file is optional. A missing ``.env`` never stops the app from starting:
every setting has a working local default. Keys already present in the real
environment always win unless ``override=True``.
"""
from __future__ import annotations

import os
from pathlib import Path


def project_root() -> Path:
    """Repository root, resolved from this file (``src/aura/core/env.py``)."""
    return Path(__file__).resolve().parents[3]


def load_dotenv(path: str | Path | None = None, *, override: bool = False) -> dict[str, str]:
    """Load ``key=value`` pairs from ``.env`` into ``os.environ``.

    Returns only the keys that were actually applied, so callers can report
    what changed without echoing secret values.
    """
    env_path = Path(path) if path is not None else project_root() / ".env"
    if not env_path.is_file():
        return {}

    applied: dict[str, str] = {}
    for raw_line in env_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("export "):
            line = line[len("export ") :].lstrip()
        if "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
            value = value[1:-1]
        if not key:
            continue
        if override or key not in os.environ:
            os.environ[key] = value
            applied[key] = value
    return applied
