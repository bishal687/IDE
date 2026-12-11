"""Baseline and reconciliation for agent-produced project file changes."""
from __future__ import annotations

import hashlib
import os
import time
import uuid
from dataclasses import dataclass
from pathlib import Path

from aura.storage.checkpoints import CheckpointManager
from aura.storage.db import AgentChangeRecord, Storage

IGNORED_DIRS = {
    ".git", "__pycache__", "node_modules", ".venv", "venv", "dist", "build",
    ".pytest_cache", ".mypy_cache", ".ruff_cache", ".idea", ".vscode",
}


@dataclass(frozen=True)
class _Snapshot:
    sha256: str
    text: str | None
    existed: bool = True


class AgentChangeTracker:
    """Capture project baselines and reconcile actual filesystem changes."""

    MAX_TEXT_BYTES = 2_000_000

    def __init__(
        self,
        storage: Storage | None,
        checkpoint_manager: CheckpointManager | None = None,
    ) -> None:
        self.storage = storage
        self.checkpoint_manager = checkpoint_manager or CheckpointManager()
        self._baselines: dict[str, dict[str, _Snapshot]] = {}
        self._checkpoints: dict[str, str] = {}

    def start_task(
        self,
        project_root: Path,
        *,
        task_id: str | None = None,
        kilo_session_id: str = "",
        project_id: str = "",
    ) -> str:
        root = project_root.resolve()
        tid = task_id or uuid.uuid4().hex[:12]
        self._baselines[tid] = self._snapshot_project(root)

        files = [root / rel for rel in self._baselines[tid]]
        try:
            checkpoint_id = self.checkpoint_manager.create(
                f"Agent task {tid}",
                root,
                files,
            )
        except Exception:
            checkpoint_id = ""
        self._checkpoints[tid] = checkpoint_id

        if self.storage is not None:
            for _rel, snap in self._baselines[tid].items():
                if not snap.existed:
                    continue
            # Store no per-file row yet; reconciliation below creates real records.
        return tid

    def finalize_task(
        self,
        task_id: str,
        project_root: Path,
        *,
        kilo_session_id: str = "",
        project_id: str = "",
    ) -> list[AgentChangeRecord]:
        root = project_root.resolve()
        baseline = self._baselines.get(task_id)
        if baseline is None:
            baseline = self._snapshot_project(root)

        final = self._snapshot_project(root)
        paths = sorted(set(baseline) | set(final))
        records: list[AgentChangeRecord] = []
        checkpoint_id = self._checkpoints.get(task_id, "")
        now = time.time()

        for rel in paths:
            before = baseline.get(rel)
            after = final.get(rel)
            if before is not None and after is not None:
                if before.sha256 == after.sha256:
                    continue
                change_type = "modified"
                original_text = before.text
                new_text = after.text
            elif before is not None:
                change_type = "deleted"
                original_text = before.text
                new_text = None
            else:
                change_type = "created"
                original_text = None
                new_text = after.text if after is not None else None

            record = AgentChangeRecord(
                task_id=task_id,
                kilo_session_id=kilo_session_id,
                project_id=project_id,
                file_path=rel,
                change_type=change_type,
                original_content=original_text,
                new_content=new_text,
                original_hash=before.sha256 if before is not None else "",
                new_hash=after.sha256 if after is not None else "",
                status="pending",
                checkpoint_id=checkpoint_id,
                timestamp=now,
                conflict=False,
            )
            records.append(record)
            if self.storage is not None:
                self.storage.save_agent_change(record)

        return records

    def list_changes(
        self,
        task_id: str | None = None,
        project_id: str | None = None,
    ) -> list[AgentChangeRecord]:
        if self.storage is None:
            return []
        return self.storage.list_agent_changes(task_id=task_id, project_id=project_id)

    def accept(self, record: AgentChangeRecord) -> bool:
        if self.storage is None:
            return False
        record.status = "accepted"
        record.conflict = False
        self.storage.save_agent_change(record)
        return True

    def reject(self, record: AgentChangeRecord, project_root: Path) -> tuple[bool, str]:
        root = project_root.resolve()
        target = (root / record.file_path).resolve()
        try:
            target.relative_to(root)
        except ValueError:
            return False, "The change is outside the project root."

        current_hash = self._hash_file(target) if target.is_file() else ""
        if record.change_type == "created":
            expected_hash = record.new_hash
        elif record.change_type == "deleted":
            expected_hash = ""
        else:
            expected_hash = record.new_hash

        if current_hash != expected_hash:
            record.status = "conflicted"
            record.conflict = True
            if self.storage is not None:
                self.storage.save_agent_change(record)
            return False, "The file changed after the agent task. Nothing was overwritten."

        try:
            if record.change_type == "created":
                if target.exists():
                    target.unlink()
            elif record.change_type == "deleted":
                if record.original_content is not None:
                    target.parent.mkdir(parents=True, exist_ok=True)
                    target.write_text(record.original_content, encoding="utf-8")
            else:
                if record.original_content is None:
                    return False, "No original content is available."
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_text(record.original_content, encoding="utf-8")
        except OSError as exc:
            return False, str(exc)

        record.status = "rejected"
        record.conflict = False
        if self.storage is not None:
            self.storage.save_agent_change(record)
        return True, ""

    def accept_task(self, task_id: str) -> int:
        count = 0
        for record in self.list_changes(task_id=task_id):
            if record.status in {"pending", "conflicted"}:
                if self.accept(record):
                    count += 1
        return count

    def reject_task(self, task_id: str, project_root: Path) -> tuple[int, list[str]]:
        rejected = 0
        conflicts: list[str] = []
        for record in self.list_changes(task_id=task_id):
            if record.status not in {"pending", "conflicted"}:
                continue
            ok, error = self.reject(record, project_root)
            if ok:
                rejected += 1
            elif error:
                conflicts.append(f"{record.file_path}: {error}")
        return rejected, conflicts

    def _snapshot_project(self, root: Path) -> dict[str, _Snapshot]:
        result: dict[str, _Snapshot] = {}
        if not root.is_dir():
            return result
        for dirpath, dirs, files in os.walk(root):
            dirs[:] = [name for name in dirs if name not in IGNORED_DIRS]
            base = Path(dirpath)
            for name in sorted(files):
                path = base / name
                try:
                    rel = str(path.resolve().relative_to(root)).replace("\\", "/")
                    stat = path.stat()
                    if stat.st_size > self.MAX_TEXT_BYTES:
                        result[rel] = _Snapshot(self._hash_file(path), None)
                    else:
                        text = path.read_text(encoding="utf-8", errors="replace")
                        result[rel] = _Snapshot(
                            hashlib.sha256(path.read_bytes()).hexdigest(),
                            text,
                        )
                except (OSError, ValueError):
                    continue
        return result

    @staticmethod
    def _hash_file(path: Path) -> str:
        if not path.is_file():
            return ""
        hasher = hashlib.sha256()
        try:
            with path.open("rb") as handle:
                for chunk in iter(lambda: handle.read(1024 * 1024), b""):
                    hasher.update(chunk)
        except OSError:
            return ""
        return hasher.hexdigest()
