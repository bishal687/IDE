"""Tests for agent filesystem change tracking and review."""
from __future__ import annotations

from pathlib import Path
import time

from aura.core.change_tracker import AgentChangeTracker
from aura.storage.checkpoints import CheckpointManager
from aura.storage.db import SessionRecord, Storage, TaskRecord


def _save_task(storage: Storage, task_id: str, root: Path) -> None:
    now = time.time()
    storage.save_session(
        SessionRecord(
            id="test-session",
            workspace_root=str(root),
            mode="code",
        )
    )
    storage.save_task(
        TaskRecord(
            id=task_id,
            session_id="test-session",
            workspace_root=str(root),
            title="Test task",
            state="running",
            started_at=now,
            updated_at=now,
        )
    )


def test_tracker_detects_created_modified_deleted_files(tmp_path: Path) -> None:
    root = tmp_path / "project"
    root.mkdir()
    (root / "modified.txt").write_text("before\n", encoding="utf-8")
    (root / "deleted.txt").write_text("remove\n", encoding="utf-8")

    storage = Storage(tmp_path / "state.db")
    _save_task(storage, "task-1", root)
    tracker = AgentChangeTracker(storage, CheckpointManager(tmp_path / "checkpoints"))
    task_id = tracker.start_task(root, task_id="task-1")

    (root / "modified.txt").write_text("after\n", encoding="utf-8")
    (root / "created.txt").write_text("new\n", encoding="utf-8")
    (root / "deleted.txt").unlink()

    records = tracker.finalize_task(task_id, root)
    by_path = {record.file_path: record.change_type for record in records}
    assert by_path == {
        "created.txt": "created",
        "deleted.txt": "deleted",
        "modified.txt": "modified",
    }


def test_reject_restores_original_and_preserves_conflict(tmp_path: Path) -> None:
    root = tmp_path / "project"
    root.mkdir()
    target = root / "file.txt"
    target.write_text("before\n", encoding="utf-8")

    storage = Storage(tmp_path / "state.db")
    _save_task(storage, "task-2", root)
    tracker = AgentChangeTracker(storage, CheckpointManager(tmp_path / "checkpoints"))
    task_id = tracker.start_task(root, task_id="task-2")
    target.write_text("agent change\n", encoding="utf-8")
    records = tracker.finalize_task(task_id, root)
    record = records[0]

    ok, error = tracker.reject(record, root)
    assert ok is True
    assert error == ""
    assert target.read_text(encoding="utf-8") == "before\n"

    target.write_text("agent change\n", encoding="utf-8")
    record.status = "pending"
    record.conflict = False
    storage.save_agent_change(record)
    target.write_text("user edit\n", encoding="utf-8")
    ok, error = tracker.reject(record, root)
    assert ok is False
    assert "Nothing was overwritten" in error
    assert target.read_text(encoding="utf-8") == "user edit\n"
