"""Unit tests for stored session history."""
from __future__ import annotations

import time
from pathlib import Path

from aura.agent.runtime import AgentRuntime
from aura.core.workspace import WorkspaceManager
from aura.storage.db import SessionRecord, Storage
from aura.tools.agent_tools import AgentTools


def _record(session_id: str, root: str, text: str, role: str = "user") -> SessionRecord:
    return SessionRecord(
        id=session_id,
        workspace_root=root,
        mode="code",
        messages=[
            {"role": "system", "content": "sys"},
            {"role": role, "content": text},
        ],
    )


def test_list_sessions_newest_first_with_time(tmp_path: Path) -> None:
    storage = Storage(tmp_path / "state.db")
    root = str(tmp_path)
    storage.save_session(_record("old", root, "first task"))
    time.sleep(0.02)
    storage.save_session(_record("new", root, "second task"))

    records = storage.list_sessions(root)
    assert [r.id for r in records] == ["new", "old"]
    assert all(r.updated_at > 0 for r in records)
    assert records[0].messages[1]["content"] == "second task"


def test_sessions_are_scoped_to_project(tmp_path: Path) -> None:
    storage = Storage(tmp_path / "state.db")
    storage.save_session(_record("a", str(tmp_path / "one"), "x"))
    storage.save_session(_record("b", str(tmp_path / "two"), "y"))
    assert [r.id for r in storage.list_sessions(str(tmp_path / "one"))] == ["a"]


def test_runtime_restores_saved_session(tmp_path: Path) -> None:
    storage = Storage(tmp_path / "state.db")
    root = str(tmp_path)
    storage.save_session(
        SessionRecord(
            id="saved1",
            workspace_root=root,
            mode="ask",
            messages=[
                {"role": "system", "content": "You are AURA."},
                {"role": "user", "content": "Explain the build."},
                {"role": "assistant", "content": "It compiles."},
                {"role": "tool", "content": "exit 0"},
            ],
        )
    )
    workspace = WorkspaceManager()
    workspace.open(tmp_path)
    runtime = AgentRuntime(object(), AgentTools(workspace), storage=storage)
    session = runtime.restore_session("saved1")
    assert session is not None
    assert session.id == "saved1"
    assert session.mode.name == "ask"
    assert session.messages[1].content == "Explain the build."
    assert runtime.sessions["saved1"] is session
    assert runtime.restore_session("missing") is None


def test_delete_session_removes_it(tmp_path: Path) -> None:
    storage = Storage(tmp_path / "state.db")
    storage.save_session(_record("gone", str(tmp_path), "task"))
    storage.delete_session("gone")
    assert storage.list_sessions(str(tmp_path)) == []
