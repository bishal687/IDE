"""Unit tests for SQLite session persistence and audit logging."""
from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest

from aura.storage import db as db_module
from aura.storage.db import KiloSessionRecord, SessionRecord, Storage


def _storage(tmp_path: Path) -> Storage:
    return Storage(tmp_path / "state.db")


def test_schema_created(tmp_path: Path) -> None:
    st = _storage(tmp_path)
    assert st.path.exists()
    assert st.schema_version == 6
    with st._connect() as conn:
        tables = {
            r[0]
            for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
        }
    assert {"sessions", "audit_log", "kilo_sessions", "tasks", "agent_changes"} <= tables


def test_v3_database_upgrades_without_losing_sessions(tmp_path: Path) -> None:
    path = tmp_path / "state.db"
    st = Storage(path)
    st.save_session(SessionRecord(id="existing", workspace_root=str(tmp_path), mode="code"))
    with st._connect() as conn:
        conn.execute("DROP TABLE kilo_sessions")
        conn.execute("PRAGMA user_version = 3")

    migrated = Storage(path)

    assert migrated.schema_version == 6
    assert migrated.load_session("existing") is not None


def test_session_round_trip(tmp_path: Path) -> None:
    st = _storage(tmp_path)
    rec = SessionRecord(
        id="abc123",
        workspace_root=str(tmp_path),
        mode="code",
        messages=[
            {"role": "system", "content": "you are helpful"},
            {"role": "user", "content": "hi"},
        ],
    )
    st.save_session(rec)

    loaded = st.load_session("abc123")
    assert loaded is not None
    assert loaded.mode == "code"
    assert len(loaded.messages) == 2
    assert loaded.messages[1]["content"] == "hi"


def test_save_session_upserts(tmp_path: Path) -> None:
    st = _storage(tmp_path)
    rec = SessionRecord(id="s1", workspace_root=str(tmp_path), mode="code", messages=[])
    st.save_session(rec)

    rec.messages.append({"role": "user", "content": "second"})
    rec.mode = "plan"
    st.save_session(rec)

    loaded = st.load_session("s1")
    assert loaded is not None
    assert loaded.mode == "plan"
    assert len(loaded.messages) == 1
    # Upsert must not create a duplicate row.
    assert len(st.list_sessions(str(tmp_path))) == 1


def test_list_sessions_orders_by_recency(tmp_path: Path) -> None:
    st = _storage(tmp_path)
    for sid in ("first", "second", "third"):
        st.save_session(SessionRecord(id=sid, workspace_root=str(tmp_path), mode="code"))
    ids = [r.id for r in st.list_sessions(str(tmp_path))]
    assert ids[0] == "third"  # most recently written first
    assert set(ids) == {"first", "second", "third"}


def test_list_sessions_scoped_to_workspace(tmp_path: Path) -> None:
    st = _storage(tmp_path)
    st.save_session(SessionRecord(id="a", workspace_root="/ws/one", mode="code"))
    st.save_session(SessionRecord(id="b", workspace_root="/ws/two", mode="code"))
    assert [r.id for r in st.list_sessions("/ws/one")] == ["a"]


def test_delete_session(tmp_path: Path) -> None:
    st = _storage(tmp_path)
    st.save_session(SessionRecord(id="gone", workspace_root=str(tmp_path), mode="code"))
    st.delete_session("gone")
    assert st.load_session("gone") is None


def test_load_missing_returns_none(tmp_path: Path) -> None:
    assert _storage(tmp_path).load_session("nope") is None


def test_audit_log_writes(tmp_path: Path) -> None:
    st = _storage(tmp_path)
    st.save_session(SessionRecord(id="s", workspace_root=str(tmp_path), mode="code"))
    st.log_audit("s", "write_file", {"path": "a.txt"}, {"ok": True}, approved=True)

    with st._connect() as conn:
        row = conn.execute(
            "SELECT tool_name, approved FROM audit_log WHERE session_id = ?", ("s",)
        ).fetchone()
    assert row is not None
    assert row[0] == "write_file"
    assert row[1] == 1


def test_kilo_session_metadata_round_trip_and_upsert(tmp_path: Path) -> None:
    st = _storage(tmp_path)
    project_id = st.get_or_create_project_id(str(tmp_path))
    rec = KiloSessionRecord(
        session_id="kilo-1",
        project_id=project_id,
        project_root=str(tmp_path),
        protocol_version=1,
        runtime_version="7.8.12",
        title="Refactor parser",
        selected_mode="code",
        selected_model="kilo/default",
        status="completed",
    )
    st.save_kilo_session(rec)
    first = st.get_kilo_session("kilo-1")

    assert first is not None
    assert first.project_id == project_id
    assert first.runtime_version == "7.8.12"
    assert first.title == "Refactor parser"
    assert first.selected_model == "kilo/default"
    assert first.status == "completed"

    rec.title = "Updated title"
    rec.status = "active"
    st.save_kilo_session(rec)
    rows = st.list_kilo_sessions(project_id)
    assert len(rows) == 1
    assert rows[0].title == "Updated title"
    assert rows[0].status == "active"
    assert rows[0].created_at == first.created_at


def test_project_id_is_stable_and_project_scoped(tmp_path: Path) -> None:
    st = _storage(tmp_path)
    root = tmp_path / "workspace"
    root.mkdir()
    other = tmp_path / "other"
    other.mkdir()

    first = st.get_or_create_project_id(str(root))
    assert st.get_or_create_project_id(str(root)) == first
    assert st.get_or_create_project_id(str(other)) != first
    assert len(st.list_projects()) == 2


def test_kilo_session_status_update_changes_activity(tmp_path: Path) -> None:
    st = _storage(tmp_path)
    project_id = st.get_or_create_project_id(str(tmp_path))
    st.save_kilo_session(
        KiloSessionRecord(
            session_id="kilo-status",
            project_id=project_id,
            project_root=str(tmp_path),
            status="active",
        )
    )

    st.update_kilo_session_status("kilo-status", "failed")

    record = st.get_kilo_session("kilo-status")
    assert record is not None
    assert record.status == "failed"
    assert record.last_activity > 0


def test_connections_set_busy_timeout(tmp_path: Path) -> None:
    st = _storage(tmp_path)
    with st._connect() as conn:
        timeout = conn.execute("PRAGMA busy_timeout").fetchone()[0]
    assert int(timeout) > 0


def test_project_id_is_stable_for_case_variant_roots(tmp_path: Path) -> None:
    st = _storage(tmp_path)
    root = tmp_path / "MixedCase"
    root.mkdir()

    first = st.get_or_create_project_id(str(root))
    second = st.get_or_create_project_id(str(root).swapcase())

    assert first == second
    assert len(st.list_projects()) == 1


def test_failed_migration_rolls_back_and_keeps_user_version(tmp_path: Path, monkeypatch) -> None:
    broken = (
        "CREATE TABLE should_not_survive (id INTEGER);\n"
        "INSERT INTO missing_table VALUES (1);\n"
    )
    monkeypatch.setattr(db_module, "MIGRATIONS", [(1, broken)])

    path = tmp_path / "broken.db"
    with pytest.raises(sqlite3.Error):
        Storage(path)

    conn = sqlite3.connect(str(path))
    try:
        version = conn.execute("PRAGMA user_version").fetchone()[0]
        tables = {
            r[0]
            for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
        }
    finally:
        conn.close()
    assert version == 0
    assert "should_not_survive" not in tables
