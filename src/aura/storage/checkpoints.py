"""Checkpoint and rollback system for file safety.

Provides the ability to create snapshots of files before agent modifications
and restore them later. Checkpoints are independent of git and work even
when git is not available.
"""
from __future__ import annotations

import hashlib
import json
import shutil
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from platformdirs import user_data_path


@dataclass
class CheckpointFile:
    """Information about a file in a checkpoint."""

    path: str  # Relative path from project root
    sha256: str
    existed: bool
    mode: int  # File permissions


@dataclass
class Checkpoint:
    """A checkpoint containing file snapshots."""

    id: str
    label: str
    created_at: float
    project_root: str
    files: list[CheckpointFile] = field(default_factory=list)


class CheckpointManager:
    """Manages checkpoints for a project.

    Checkpoints are stored in `<data_dir>/checkpoints/<checkpoint_id>/`
    with a manifest.json file containing metadata.
    """

    def __init__(self, data_dir: Path | None = None) -> None:
        if data_dir is None:
            data_dir = user_data_path("aura-ide", ensure_exists=True)
        self._checkpoints_dir = data_dir / "checkpoints"
        self._checkpoints_dir.mkdir(parents=True, exist_ok=True)

    def _checkpoint_dir(self, checkpoint_id: str) -> Path:
        """Get the directory for a specific checkpoint."""
        return self._checkpoints_dir / checkpoint_id

    def _manifest_path(self, checkpoint_id: str) -> Path:
        """Get the manifest file path for a checkpoint."""
        return self._checkpoint_dir(checkpoint_id) / "manifest.json"

    def _file_path(self, checkpoint_id: str, rel_path: str) -> Path:
        """Get the stored file path for a checkpointed file."""
        # Replace / with __ to avoid subdirectory issues
        safe_name = rel_path.replace("/", "__").replace("\\", "__")
        return self._checkpoint_dir(checkpoint_id) / safe_name

    def _sha256(self, path: Path) -> str:
        """Calculate SHA256 hash of a file."""
        hasher = hashlib.sha256()
        with path.open("rb") as f:
            for chunk in iter(lambda: f.read(8192), b""):
                hasher.update(chunk)
        return hasher.hexdigest()

    def create(
        self,
        label: str,
        project_root: Path,
        files: list[Path],
    ) -> str:
        """Create a checkpoint with snapshots of the given files.

        Args:
            label: Human-readable label for the checkpoint
            project_root: Root directory of the project
            files: List of file paths to snapshot (relative or absolute)

        Returns:
            Checkpoint ID
        """
        checkpoint_id = f"{int(time.time() * 1000)}_{hash(label) & 0xFFFFFFFF:08x}"
        checkpoint_dir = self._checkpoint_dir(checkpoint_id)
        checkpoint_dir.mkdir(parents=True, exist_ok=True)

        manifest: list[dict[str, Any]] = []
        root = Path(project_root).resolve()

        for file_path in files:
            file_path = Path(file_path)
            # Resolve relative to project root
            if not file_path.is_absolute():
                file_path = root / file_path
            file_path = file_path.resolve()

            try:
                rel_path = str(file_path.relative_to(root))
            except ValueError:
                # File is outside project root, skip
                continue

            existed = file_path.exists()
            sha256 = ""
            mode = 0o644

            if existed and file_path.is_file():
                # Copy file to checkpoint directory
                stored_path = self._file_path(checkpoint_id, rel_path)
                shutil.copy2(file_path, stored_path)
                sha256 = self._sha256(file_path)
                mode = file_path.stat().st_mode

            manifest.append({
                "path": rel_path,
                "sha256": sha256,
                "existed": existed,
                "mode": mode,
            })

        # Write manifest
        checkpoint_data = {
            "id": checkpoint_id,
            "label": label,
            "created_at": time.time(),
            "project_root": str(root),
            "files": manifest,
        }

        manifest_path = self._manifest_path(checkpoint_id)
        manifest_path.write_text(json.dumps(checkpoint_data, indent=2), encoding="utf-8")

        return checkpoint_id

    def get(self, checkpoint_id: str) -> Checkpoint | None:
        """Get checkpoint metadata by ID."""
        manifest_path = self._manifest_path(checkpoint_id)
        if not manifest_path.exists():
            return None

        try:
            data = json.loads(manifest_path.read_text(encoding="utf-8"))
            files = [
                CheckpointFile(
                    path=f["path"],
                    sha256=f["sha256"],
                    existed=f["existed"],
                    mode=f["mode"],
                )
                for f in data["files"]
            ]
            return Checkpoint(
                id=data["id"],
                label=data["label"],
                created_at=data["created_at"],
                project_root=data["project_root"],
                files=files,
            )
        except Exception:
            return None

    def list(self, project_root: Path) -> list[Checkpoint]:
        """List all checkpoints for a project, newest first."""
        root_str = str(Path(project_root).resolve())
        checkpoints: list[Checkpoint] = []

        for checkpoint_dir in self._checkpoints_dir.iterdir():
            if not checkpoint_dir.is_dir():
                continue

            manifest_path = checkpoint_dir / "manifest.json"
            if not manifest_path.exists():
                continue

            try:
                data = json.loads(manifest_path.read_text(encoding="utf-8"))
                if data.get("project_root") == root_str:
                    files = [
                        CheckpointFile(
                            path=f["path"],
                            sha256=f["sha256"],
                            existed=f["existed"],
                            mode=f["mode"],
                        )
                        for f in data["files"]
                    ]
                    checkpoints.append(
                        Checkpoint(
                            id=data["id"],
                            label=data["label"],
                            created_at=data["created_at"],
                            project_root=data["project_root"],
                            files=files,
                        )
                    )
            except Exception:
                continue

        checkpoints.sort(key=lambda c: c.created_at, reverse=True)
        return checkpoints

    def restore_file(self, checkpoint_id: str, file_path: Path) -> bool:
        """Restore a single file from a checkpoint.

        Args:
            checkpoint_id: Checkpoint ID
            file_path: Path to restore (relative or absolute to project root)

        Returns:
            True if restored successfully, False otherwise
        """
        checkpoint = self.get(checkpoint_id)
        if checkpoint is None:
            return False

        root = Path(checkpoint.project_root)
        file_path = Path(file_path)
        if not file_path.is_absolute():
            file_path = root / file_path
        file_path = file_path.resolve()

        try:
            rel_path = str(file_path.relative_to(root))
        except ValueError:
            return False

        # Find the file in the checkpoint
        checkpoint_file = None
        for cf in checkpoint.files:
            if cf.path == rel_path:
                checkpoint_file = cf
                break

        if checkpoint_file is None:
            return False

        # If the file didn't exist before, delete it
        if not checkpoint_file.existed:
            if file_path.exists():
                file_path.unlink()
            return True

        # Restore from checkpoint
        stored_path = self._file_path(checkpoint_id, rel_path)
        if not stored_path.exists():
            return False

        # Ensure parent directory exists
        file_path.parent.mkdir(parents=True, exist_ok=True)

        # Copy file back
        shutil.copy2(stored_path, file_path)
        # Restore permissions
        file_path.chmod(checkpoint_file.mode)

        return True

    def restore_all(self, checkpoint_id: str) -> bool:
        """Restore all files from a checkpoint.

        Args:
            checkpoint_id: Checkpoint ID

        Returns:
            True if all files restored successfully, False otherwise
        """
        checkpoint = self.get(checkpoint_id)
        if checkpoint is None:
            return False

        root = Path(checkpoint.project_root)
        success = True

        for cf in checkpoint.files:
            file_path = root / cf.path
            try:
                if not cf.existed:
                    if file_path.exists():
                        file_path.unlink()
                else:
                    stored_path = self._file_path(checkpoint_id, cf.path)
                    if stored_path.exists():
                        file_path.parent.mkdir(parents=True, exist_ok=True)
                        shutil.copy2(stored_path, file_path)
                        file_path.chmod(cf.mode)
                    else:
                        success = False
            except Exception:
                success = False

        return success

    def diff_against(self, checkpoint_id: str, file_path: Path) -> tuple[str, str] | None:
        """Get the old and new content of a file for diffing.

        Args:
            checkpoint_id: Checkpoint ID
            file_path: Path to diff (relative or absolute to project root)

        Returns:
            Tuple of (old_content, new_content) or None if not found
        """
        checkpoint = self.get(checkpoint_id)
        if checkpoint is None:
            return None

        root = Path(checkpoint.project_root)
        file_path = Path(file_path)
        if not file_path.is_absolute():
            file_path = root / file_path
        file_path = file_path.resolve()

        try:
            rel_path = str(file_path.relative_to(root))
        except ValueError:
            return None

        # Find the file in the checkpoint
        checkpoint_file = None
        for cf in checkpoint.files:
            if cf.path == rel_path:
                checkpoint_file = cf
                break

        if checkpoint_file is None:
            return None

        # Get old content from checkpoint
        old_content = ""
        if checkpoint_file.existed:
            stored_path = self._file_path(checkpoint_id, rel_path)
            if stored_path.exists():
                old_content = stored_path.read_text(encoding="utf-8", errors="replace")

        # Get new content from current file
        new_content = ""
        if file_path.exists():
            new_content = file_path.read_text(encoding="utf-8", errors="replace")

        return old_content, new_content

    def delete(self, checkpoint_id: str) -> bool:
        """Delete a checkpoint and all its files.

        Args:
            checkpoint_id: Checkpoint ID

        Returns:
            True if deleted successfully, False otherwise
        """
        checkpoint_dir = self._checkpoint_dir(checkpoint_id)
        if not checkpoint_dir.exists():
            return False

        try:
            shutil.rmtree(checkpoint_dir)
            return True
        except Exception:
            return False

    def cleanup_old(self, project_root: Path, max_count: int = 10) -> int:
        """Delete old checkpoints beyond max_count.

        Args:
            project_root: Project root path
            max_count: Maximum number of checkpoints to keep

        Returns:
            Number of checkpoints deleted
        """
        checkpoints = self.list(project_root)
        if len(checkpoints) <= max_count:
            return 0

        to_delete = checkpoints[max_count:]
        deleted = 0
        for checkpoint in to_delete:
            if self.delete(checkpoint.id):
                deleted += 1

        return deleted
