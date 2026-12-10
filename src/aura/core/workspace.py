"""Workspace management and path sandbox helpers."""
from __future__ import annotations

from pathlib import Path


class WorkspaceManager:
    def __init__(self) -> None:
        self.root: Path | None = None

    def open(self, path: str | Path) -> Path:
        root = Path(path).expanduser().resolve()
        if not root.exists() or not root.is_dir():
            raise ValueError(f"Workspace does not exist: {root}")
        self.root = root
        return root

    def close(self) -> None:
        self.root = None

    def resolve(self, path: str | Path) -> Path:
        if self.root is None:
            raise RuntimeError("No workspace open")
        candidate = Path(path)
        if not candidate.is_absolute():
            candidate = self.root / candidate
        resolved = candidate.resolve()
        root = self.root.resolve()
        try:
            resolved.relative_to(root)
        except ValueError as exc:
            raise PermissionError(f"Path outside workspace: {resolved}") from exc
        return resolved

    def is_within_workspace(self, path: str | Path) -> bool:
        try:
            self.resolve(path)
            return True
        except Exception:
            return False
