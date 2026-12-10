"""SQLite persistence for sessions, audit log, usage events, and checkpoints."""
from __future__ import annotations

import json
import os
import sqlite3
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from aura.core.config import data_dir

# Migration 1 — original schema.
_SCHEMA_V1 = """
CREATE TABLE IF NOT EXISTS sessions (
    id TEXT PRIMARY KEY,
    workspace_root TEXT NOT NULL,
    mode TEXT NOT NULL DEFAULT 'code',
    created_at REAL NOT NULL,
    updated_at REAL NOT NULL,
    messages_json TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS audit_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id TEXT NOT NULL,
    tool_name TEXT NOT NULL,
    args_json TEXT NOT NULL,
    result_json TEXT,
    approved INTEGER NOT NULL DEFAULT 0,
    created_at REAL NOT NULL,
    FOREIGN KEY (session_id) REFERENCES sessions(id) ON DELETE CASCADE
);
"""

# Migration 2 — token usage accounting, command policy audit, and projects.
_SCHEMA_V2 = """
CREATE TABLE IF NOT EXISTS usage_events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id TEXT NOT NULL DEFAULT '',
    project_id TEXT NOT NULL DEFAULT '',
    provider TEXT NOT NULL DEFAULT '',
    model TEXT NOT NULL DEFAULT '',
    input_tokens INTEGER NOT NULL DEFAULT 0,
    output_tokens INTEGER NOT NULL DEFAULT 0,
    cached_tokens INTEGER NOT NULL DEFAULT 0,
    reasoning_tokens INTEGER NOT NULL DEFAULT 0,
    total_tokens INTEGER NOT NULL DEFAULT 0,
    source TEXT NOT NULL DEFAULT 'provider',
    estimated_cost REAL,
    created_at REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_usage_session ON usage_events(session_id);
CREATE INDEX IF NOT EXISTS idx_usage_created ON usage_events(created_at);
CREATE INDEX IF NOT EXISTS idx_usage_project ON usage_events(project_id);

CREATE TABLE IF NOT EXISTS projects (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    root TEXT NOT NULL UNIQUE,
    is_git INTEGER NOT NULL DEFAULT 0,
    languages TEXT NOT NULL DEFAULT '',
    instructions TEXT NOT NULL DEFAULT '',
    is_trusted INTEGER NOT NULL DEFAULT 0,
    created_at REAL NOT NULL,
    last_opened REAL NOT NULL
);

CREATE TABLE IF NOT EXISTS checkpoints (
    id TEXT PRIMARY KEY,
    project_root TEXT NOT NULL,
    label TEXT NOT NULL DEFAULT '',
    file_count INTEGER NOT NULL DEFAULT 0,
    created_at REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_checkpoint_project ON checkpoints(project_root, created_at);
"""

# Migration 3 - local project memory facts from deterministic scans.
_SCHEMA_V3 = """
CREATE TABLE IF NOT EXISTS project_memory (
    id TEXT PRIMARY KEY,
    project_root TEXT NOT NULL,
    kind TEXT NOT NULL,
    content TEXT NOT NULL,
    source TEXT NOT NULL DEFAULT '',
    created_at REAL NOT NULL,
    updated_at REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_memory_project ON project_memory(project_root, kind);
"""

_SCHEMA_V4 = """
CREATE TABLE IF NOT EXISTS kilo_sessions (
    session_id TEXT PRIMARY KEY,
    project_id TEXT NOT NULL,
    project_root TEXT NOT NULL,
    protocol_version INTEGER NOT NULL,
    runtime_version TEXT NOT NULL DEFAULT '',
    title TEXT NOT NULL DEFAULT '',
    created_at REAL NOT NULL,
    last_activity REAL NOT NULL,
    selected_mode TEXT NOT NULL DEFAULT '',
    selected_model TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'idle'
);
CREATE INDEX IF NOT EXISTS idx_kilo_sessions_project
    ON kilo_sessions(project_id, last_activity DESC);
"""

# Migration 5 — structured task lifecycle for agent workflow tracking.
_SCHEMA_V5 = """
CREATE TABLE IF NOT EXISTS tasks (
    id TEXT PRIMARY KEY,
    session_id TEXT NOT NULL,
    workspace_root TEXT NOT NULL,
    title TEXT NOT NULL DEFAULT '',
    description TEXT NOT NULL DEFAULT '',
    state TEXT NOT NULL DEFAULT 'created',
    mode TEXT NOT NULL DEFAULT 'code',
    plan_json TEXT NOT NULL DEFAULT '[]',
    current_step TEXT NOT NULL DEFAULT '',
    failure_reason TEXT NOT NULL DEFAULT '',
    completion_summary TEXT NOT NULL DEFAULT '',
    started_at REAL NOT NULL,
    updated_at REAL NOT NULL,
    completed_at REAL,
    FOREIGN KEY (session_id) REFERENCES sessions(id) ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS idx_tasks_session ON tasks(session_id);
CREATE INDEX IF NOT EXISTS idx_tasks_state ON tasks(state);
CREATE INDEX IF NOT EXISTS idx_tasks_updated ON tasks(updated_at DESC);
"""

_SCHEMA_V6 = """
CREATE TABLE IF NOT EXISTS agent_changes (
    task_id TEXT NOT NULL,
    kilo_session_id TEXT NOT NULL DEFAULT '',
    project_id TEXT NOT NULL DEFAULT '',
    file_path TEXT NOT NULL,
    change_type TEXT NOT NULL,
    original_content TEXT,
    new_content TEXT,
    original_hash TEXT NOT NULL DEFAULT '',
    new_hash TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'pending',
    checkpoint_id TEXT NOT NULL DEFAULT '',
    timestamp REAL NOT NULL,
    conflict INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (task_id, file_path),
    FOREIGN KEY (task_id) REFERENCES tasks(id) ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS idx_agent_changes_project
    ON agent_changes(project_id, timestamp DESC);
CREATE INDEX IF NOT EXISTS idx_agent_changes_status
    ON agent_changes(status);
"""

MIGRATIONS: list[tuple[int, str]] = [
    (1, _SCHEMA_V1),
    (2, _SCHEMA_V2),
    (3, _SCHEMA_V3),
    (4, _SCHEMA_V4),
    (5, _SCHEMA_V5),
    (6, _SCHEMA_V6),
]
LATEST_VERSION = MIGRATIONS[-1][0]

# Kept for backwards compatibility with anything importing SCHEMA.
SCHEMA = _SCHEMA_V1


def _split_statements(script: str) -> list[str]:
    """Split a migration script into individual SQL statements."""
    statements: list[str] = []
    buffer = ""
    for line in script.splitlines():
        if not line.strip():
            continue
        buffer += line + "\n"
        if sqlite3.complete_statement(buffer):
            statements.append(buffer.strip())
            buffer = ""
    if buffer.strip():
        statements.append(buffer.strip())
    return statements


def _project_key(root: str) -> str:
    """Normalised, case-insensitive key used to match project roots."""
    return os.path.normcase(os.path.normpath(str(root))).casefold()


@dataclass
class SessionRecord:
    id: str
    workspace_root: str
    mode: str
    messages: list[dict[str, Any]] = field(default_factory=list)
    updated_at: float = 0.0


@dataclass
class UsageRecord:
    provider: str
    model: str
    input_tokens: int = 0
    output_tokens: int = 0
    cached_tokens: int = 0
    reasoning_tokens: int = 0
    source: str = "provider"
    estimated_cost: float | None = None
    session_id: str = ""
    project_id: str = ""
    created_at: float = 0.0

    @property
    def total_tokens(self) -> int:
        return self.input_tokens + self.output_tokens


@dataclass
class ProjectRecord:
    id: str
    name: str
    root: str
    is_git: bool = False
    languages: list[str] = field(default_factory=list)
    instructions: str = ""
    is_trusted: bool = False
    created_at: float = 0.0
    last_opened: float = 0.0


@dataclass
class KiloSessionRecord:
    session_id: str
    project_id: str
    project_root: str
    protocol_version: int = 1
    runtime_version: str = ""
    title: str = ""
    created_at: float = 0.0
    last_activity: float = 0.0
    selected_mode: str = ""
    selected_model: str = ""
    status: str = "idle"


@dataclass
class MemoryRecord:
    kind: str
    content: str
    source: str = ""
    id: str = ""
    project_root: str = ""


@dataclass
class TaskRecord:
    id: str
    session_id: str
    workspace_root: str
    title: str = ""
    description: str = ""
    state: str = "created"
    mode: str = "code"
    plan_json: str = "[]"
    current_step: str = ""
    failure_reason: str = ""
    completion_summary: str = ""
    started_at: float = 0.0
    updated_at: float = 0.0
    completed_at: float | None = None


@dataclass
class AgentChangeRecord:
    task_id: str
    kilo_session_id: str
    project_id: str
    file_path: str
    change_type: str
    original_content: str | None
    new_content: str | None
    original_hash: str
    new_hash: str
    status: str = "pending"
    checkpoint_id: str = ""
    timestamp: float = 0.0
    conflict: bool = False


class Storage:
    """SQLite-backed storage for sessions, audit, usage, projects, checkpoints."""

    def __init__(self, path: Path | None = None) -> None:
        self.path = path or (data_dir() / "state.db")
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._init_db()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self.path), timeout=30)
        conn.execute("PRAGMA busy_timeout = 5000")
        conn.execute("PRAGMA journal_mode = WAL")
        conn.execute("PRAGMA foreign_keys = ON")
        return conn

    def _init_db(self) -> None:
        """Apply any migrations the database has not seen yet."""
        with self._connect() as conn:
            current = conn.execute("PRAGMA user_version").fetchone()[0]
            for version, script in MIGRATIONS:
                if version <= current:
                    continue
                try:
                    conn.execute("BEGIN")
                    for statement in _split_statements(script):
                        conn.execute(statement)
                    conn.execute(f"PRAGMA user_version = {version}")
                    conn.commit()
                except Exception:
                    conn.rollback()
                    raise

    @property
    def schema_version(self) -> int:
        with self._connect() as conn:
            return int(conn.execute("PRAGMA user_version").fetchone()[0])

    def save_session(self, record: SessionRecord) -> None:
        import time

        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO sessions (id, workspace_root, mode, created_at, updated_at, messages_json)
                VALUES (:id, :ws, :mode, :now, :now, :msgs)
                ON CONFLICT(id) DO UPDATE SET
                    mode = excluded.mode,
                    updated_at = excluded.updated_at,
                    messages_json = excluded.messages_json
                """,
                {
                    "id": record.id,
                    "ws": record.workspace_root,
                    "mode": record.mode,
                    "now": time.time(),
                    "msgs": json.dumps(record.messages, ensure_ascii=False),
                },
            )

    def load_session(self, session_id: str) -> SessionRecord | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT id, workspace_root, mode, messages_json, updated_at "
                "FROM sessions WHERE id = ?",
                (session_id,),
            ).fetchone()
        if row is None:
            return None
        return SessionRecord(
            id=row[0],
            workspace_root=row[1],
            mode=row[2],
            messages=json.loads(row[3] or "[]"),
            updated_at=row[4],
        )

    def list_sessions(self, workspace_root: str) -> list[SessionRecord]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT id, workspace_root, mode, messages_json, updated_at FROM sessions "
                "WHERE workspace_root = ? ORDER BY updated_at DESC",
                (workspace_root,),
            ).fetchall()
        return [
            SessionRecord(
                id=r[0],
                workspace_root=r[1],
                mode=r[2],
                messages=json.loads(r[3] or "[]"),
                updated_at=r[4],
            )
            for r in rows
        ]

    def delete_session(self, session_id: str) -> None:
        with self._connect() as conn:
            conn.execute("DELETE FROM sessions WHERE id = ?", (session_id,))

    def log_audit(
        self,
        session_id: str,
        tool_name: str,
        args: dict[str, Any],
        result: dict[str, Any] | None = None,
        approved: bool = False,
    ) -> None:
        import time

        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO audit_log (session_id, tool_name, args_json, result_json, approved, created_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    session_id,
                    tool_name,
                    json.dumps(args, ensure_ascii=False),
                    json.dumps(result, ensure_ascii=False) if result else None,
                    1 if approved else 0,
                    time.time(),
                ),
            )

    # -- usage ---------------------------------------------------------
    def record_usage(self, rec: UsageRecord) -> None:
        import time

        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO usage_events (
                    session_id, project_id, provider, model,
                    input_tokens, output_tokens, cached_tokens, reasoning_tokens,
                    total_tokens, source, estimated_cost, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    rec.session_id,
                    rec.project_id,
                    rec.provider,
                    rec.model,
                    rec.input_tokens,
                    rec.output_tokens,
                    rec.cached_tokens,
                    rec.reasoning_tokens,
                    rec.total_tokens,
                    rec.source,
                    rec.estimated_cost,
                    rec.created_at or time.time(),
                ),
            )

    def usage_rows(self, *, session_id: str | None = None, project_id: str | None = None,
                   since: float | None = None) -> list[UsageRecord]:
        clauses: list[str] = []
        params: list[Any] = []
        if session_id is not None:
            clauses.append("session_id = ?")
            params.append(session_id)
        if project_id is not None:
            clauses.append("project_id = ?")
            params.append(project_id)
        if since is not None:
            clauses.append("created_at >= ?")
            params.append(since)
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        sql = (
            "SELECT provider, model, input_tokens, output_tokens, cached_tokens, "
            "reasoning_tokens, source, estimated_cost, session_id, project_id, created_at "
            f"FROM usage_events {where} ORDER BY created_at ASC"
        )
        with self._connect() as conn:
            rows = conn.execute(sql, params).fetchall()
        return [
            UsageRecord(
                provider=r[0], model=r[1], input_tokens=r[2], output_tokens=r[3],
                cached_tokens=r[4], reasoning_tokens=r[5], source=r[6],
                estimated_cost=r[7], session_id=r[8], project_id=r[9], created_at=r[10],
            )
            for r in rows
        ]

    def usage_totals(self, *, session_id: str | None = None,
                     project_id: str | None = None, since: float | None = None) -> dict[str, Any]:
        rows = self.usage_rows(session_id=session_id, project_id=project_id, since=since)
        costs = [r.estimated_cost for r in rows if r.estimated_cost is not None]
        return {
            "requests": len(rows),
            "input_tokens": sum(r.input_tokens for r in rows),
            "output_tokens": sum(r.output_tokens for r in rows),
            "cached_tokens": sum(r.cached_tokens for r in rows),
            "total_tokens": sum(r.total_tokens for r in rows),
            # None means "we could not price some or all of this" — never coerce to 0.0.
            "cost": round(sum(costs), 6) if costs else None,
            "priced_requests": len(costs),
        }

    # -- projects ------------------------------------------------------
    def save_project(self, rec: ProjectRecord) -> None:
        import time

        now = time.time()
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO projects (id, name, root, is_git, languages, instructions,
                                      is_trusted, created_at, last_opened)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(id) DO UPDATE SET
                    name = excluded.name,
                    root = excluded.root,
                    is_git = excluded.is_git,
                    languages = excluded.languages,
                    instructions = excluded.instructions,
                    is_trusted = excluded.is_trusted,
                    last_opened = excluded.last_opened
                """,
                (
                    rec.id, rec.name, rec.root, 1 if rec.is_git else 0,
                    ",".join(rec.languages), rec.instructions,
                    1 if rec.is_trusted else 0,
                    rec.created_at or now, rec.last_opened or now,
                ),
            )

    def list_projects(self) -> list[ProjectRecord]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT id, name, root, is_git, languages, instructions, is_trusted, "
                "created_at, last_opened FROM projects ORDER BY last_opened DESC"
            ).fetchall()
        return [
            ProjectRecord(
                id=r[0], name=r[1], root=r[2], is_git=bool(r[3]),
                languages=[s for s in (r[4] or "").split(",") if s],
                instructions=r[5] or "", is_trusted=bool(r[6]),
                created_at=r[7], last_opened=r[8],
            )
            for r in rows
        ]

    def delete_project(self, project_id: str) -> None:
        with self._connect() as conn:
            conn.execute("DELETE FROM projects WHERE id = ?", (project_id,))

    def get_or_create_project_id(self, root: str) -> str:
        """Return the existing project ID or register a project for ACP metadata."""
        resolved_root = str(Path(root).resolve())
        normalized_root = _project_key(resolved_root)
        now = time.time()
        with self._connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            existing_id = self._find_project_id(conn, normalized_root)
            if existing_id is not None:
                conn.execute(
                    "UPDATE projects SET last_opened = ? WHERE id = ?",
                    (now, existing_id),
                )
                return existing_id

            project_id = uuid.uuid5(uuid.NAMESPACE_URL, normalized_root).hex
            project_name = Path(resolved_root).name or resolved_root
            try:
                conn.execute(
                    """
                    INSERT INTO projects (
                        id, name, root, is_git, languages, instructions, is_trusted,
                        created_at, last_opened
                    ) VALUES (?, ?, ?, ?, '', '', 0, ?, ?)
                    """,
                    (
                        project_id,
                        project_name,
                        resolved_root,
                        1 if (Path(resolved_root) / ".git").exists() else 0,
                        now,
                        now,
                    ),
                )
            except sqlite3.IntegrityError:
                # Another root spelling already owns this project.
                found = self._find_project_id(conn, normalized_root)
                if found is None:
                    raise
                return found
        return project_id

    @staticmethod
    def _find_project_id(conn: sqlite3.Connection, normalized_root: str) -> str | None:
        rows = conn.execute("SELECT id, root FROM projects").fetchall()
        for project_id, existing_root in rows:
            if _project_key(str(existing_root)) == normalized_root:
                return str(project_id)
        return None

    def save_kilo_session(self, record: KiloSessionRecord) -> None:
        now = time.time()
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO kilo_sessions (
                    session_id, project_id, project_root, protocol_version, runtime_version,
                    title, created_at, last_activity, selected_mode, selected_model, status
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(session_id) DO UPDATE SET
                    project_id = excluded.project_id,
                    project_root = excluded.project_root,
                    protocol_version = excluded.protocol_version,
                    runtime_version = excluded.runtime_version,
                    title = excluded.title,
                    last_activity = excluded.last_activity,
                    selected_mode = excluded.selected_mode,
                    selected_model = excluded.selected_model,
                    status = excluded.status
                """,
                (
                    record.session_id,
                    record.project_id,
                    record.project_root,
                    record.protocol_version,
                    record.runtime_version,
                    record.title,
                    record.created_at or now,
                    record.last_activity or now,
                    record.selected_mode,
                    record.selected_model,
                    record.status,
                ),
            )

    def get_kilo_session(self, session_id: str) -> KiloSessionRecord | None:
        with self._connect() as conn:
            row = conn.execute(
                """
                SELECT session_id, project_id, project_root, protocol_version, runtime_version,
                       title, created_at, last_activity, selected_mode, selected_model, status
                FROM kilo_sessions WHERE session_id = ?
                """,
                (session_id,),
            ).fetchone()
        return self._kilo_session_from_row(row) if row is not None else None

    def list_kilo_sessions(self, project_id: str) -> list[KiloSessionRecord]:
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT session_id, project_id, project_root, protocol_version, runtime_version,
                       title, created_at, last_activity, selected_mode, selected_model, status
                FROM kilo_sessions WHERE project_id = ?
                ORDER BY last_activity DESC
                """,
                (project_id,),
            ).fetchall()
        return [self._kilo_session_from_row(row) for row in rows]

    def update_kilo_session_status(self, session_id: str, status: str) -> None:
        if not status.strip():
            raise ValueError("Kilo session status must be non-empty")
        with self._connect() as conn:
            conn.execute(
                "UPDATE kilo_sessions SET status = ?, last_activity = ? WHERE session_id = ?",
                (status, time.time(), session_id),
            )

    def delete_kilo_session(self, session_id: str) -> None:
        with self._connect() as conn:
            conn.execute("DELETE FROM kilo_sessions WHERE session_id = ?", (session_id,))

    @staticmethod
    def _kilo_session_from_row(row: tuple[Any, ...]) -> KiloSessionRecord:
        return KiloSessionRecord(
            session_id=row[0],
            project_id=row[1],
            project_root=row[2],
            protocol_version=row[3],
            runtime_version=row[4],
            title=row[5],
            created_at=row[6],
            last_activity=row[7],
            selected_mode=row[8],
            selected_model=row[9],
            status=row[10],
        )

    # -- checkpoints ---------------------------------------------------
    def save_checkpoint_meta(self, cid: str, project_root: str, label: str, file_count: int) -> None:
        import time

        with self._connect() as conn:
            conn.execute(
                "INSERT OR REPLACE INTO checkpoints (id, project_root, label, file_count, created_at) "
                "VALUES (?, ?, ?, ?, ?)",
                (cid, project_root, label, file_count, time.time()),
            )

    def list_checkpoints(self, project_root: str, limit: int = 50) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT id, label, file_count, created_at FROM checkpoints "
                "WHERE project_root = ? ORDER BY created_at DESC LIMIT ?",
                (project_root, limit),
            ).fetchall()
        return [
            {"id": r[0], "label": r[1], "file_count": r[2], "created_at": r[3]}
            for r in rows
        ]

    def delete_checkpoint_meta(self, cid: str) -> None:
        with self._connect() as conn:
            conn.execute("DELETE FROM checkpoints WHERE id = ?", (cid,))

    # -- project memory ------------------------------------------------
    def replace_project_memory(self, project_root: str, facts: list[Any]) -> int:
        """Replace stored facts for one project. Other projects are untouched."""
        import time
        import uuid

        now = time.time()
        rows = [
            (uuid.uuid4().hex, project_root, fact.kind, fact.content, fact.source, now, now)
            for fact in facts
        ]
        with self._connect() as conn:
            conn.execute("DELETE FROM project_memory WHERE project_root = ?", (project_root,))
            conn.executemany(
                "INSERT INTO project_memory "
                "(id, project_root, kind, content, source, created_at, updated_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?)",
                rows,
            )
        return len(rows)

    def project_memory(self, project_root: str) -> list[MemoryRecord]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT id, project_root, kind, content, source FROM project_memory "
                "WHERE project_root = ? ORDER BY rowid",
                (project_root,),
            ).fetchall()
        return [
            MemoryRecord(kind=r[2], content=r[3], source=r[4], id=r[0], project_root=r[1])
            for r in rows
        ]

    def clear_project_memory(self, project_root: str) -> int:
        with self._connect() as conn:
            cur = conn.execute("DELETE FROM project_memory WHERE project_root = ?", (project_root,))
        return int(cur.rowcount or 0)

    # -- tasks ----------------------------------------------------------
    def save_task(self, record: TaskRecord) -> None:
        import time

        now = time.time()
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO tasks (
                    id, session_id, workspace_root, title, description, state, mode,
                    plan_json, current_step, failure_reason, completion_summary,
                    started_at, updated_at, completed_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(id) DO UPDATE SET
                    session_id = excluded.session_id,
                    workspace_root = excluded.workspace_root,
                    title = excluded.title,
                    description = excluded.description,
                    state = excluded.state,
                    mode = excluded.mode,
                    plan_json = excluded.plan_json,
                    current_step = excluded.current_step,
                    failure_reason = excluded.failure_reason,
                    completion_summary = excluded.completion_summary,
                    started_at = excluded.started_at,
                    updated_at = excluded.updated_at,
                    completed_at = excluded.completed_at
                """,
                (
                    record.id, record.session_id, record.workspace_root,
                    record.title, record.description, record.state, record.mode,
                    record.plan_json, record.current_step, record.failure_reason,
                    record.completion_summary, record.started_at,
                    record.updated_at or now, record.completed_at,
                ),
            )

    def load_task(self, task_id: str) -> TaskRecord | None:
        with self._connect() as conn:
            row = conn.execute(
                """
                SELECT id, session_id, workspace_root, title, description, state, mode,
                       plan_json, current_step, failure_reason, completion_summary,
                       started_at, updated_at, completed_at
                FROM tasks WHERE id = ?
                """,
                (task_id,),
            ).fetchone()
        if row is None:
            return None
        return TaskRecord(
            id=row[0], session_id=row[1], workspace_root=row[2], title=row[3],
            description=row[4], state=row[5], mode=row[6], plan_json=row[7],
            current_step=row[8], failure_reason=row[9], completion_summary=row[10],
            started_at=row[11], updated_at=row[12], completed_at=row[13],
        )

    def list_tasks(self, session_id: str | None = None,
                   state: str | None = None) -> list[TaskRecord]:
        clauses: list[str] = []
        params: list[Any] = []
        if session_id is not None:
            clauses.append("session_id = ?")
            params.append(session_id)
        if state is not None:
            clauses.append("state = ?")
            params.append(state)
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        sql = (
            f"SELECT id, session_id, workspace_root, title, description, state, mode, "
            f"plan_json, current_step, failure_reason, completion_summary, "
            f"started_at, updated_at, completed_at FROM tasks {where} "
            f"ORDER BY updated_at DESC"
        )
        with self._connect() as conn:
            rows = conn.execute(sql, params).fetchall()
        return [
            TaskRecord(
                id=r[0], session_id=r[1], workspace_root=r[2], title=r[3],
                description=r[4], state=r[5], mode=r[6], plan_json=r[7],
                current_step=r[8], failure_reason=r[9], completion_summary=r[10],
                started_at=r[11], updated_at=r[12], completed_at=r[13],
            )
            for r in rows
        ]

    def delete_task(self, task_id: str) -> None:
        with self._connect() as conn:
            conn.execute("DELETE FROM tasks WHERE id = ?", (task_id,))

    # -- agent changes --------------------------------------------------
    def save_agent_change(self, record: AgentChangeRecord) -> None:
        import time

        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO agent_changes (
                    task_id, kilo_session_id, project_id, file_path, change_type,
                    original_content, new_content, original_hash, new_hash, status,
                    checkpoint_id, timestamp, conflict
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(task_id, file_path) DO UPDATE SET
                    kilo_session_id = excluded.kilo_session_id,
                    project_id = excluded.project_id,
                    change_type = excluded.change_type,
                    original_content = excluded.original_content,
                    new_content = excluded.new_content,
                    original_hash = excluded.original_hash,
                    new_hash = excluded.new_hash,
                    status = excluded.status,
                    checkpoint_id = excluded.checkpoint_id,
                    timestamp = excluded.timestamp,
                    conflict = excluded.conflict
                """,
                (
                    record.task_id, record.kilo_session_id, record.project_id,
                    record.file_path, record.change_type, record.original_content,
                    record.new_content, record.original_hash, record.new_hash,
                    record.status, record.checkpoint_id,
                    record.timestamp or time.time(), int(record.conflict),
                ),
            )

    def list_agent_changes(
        self,
        task_id: str | None = None,
        project_id: str | None = None,
    ) -> list[AgentChangeRecord]:
        clauses: list[str] = []
        params: list[Any] = []
        if task_id is not None:
            clauses.append("task_id = ?")
            params.append(task_id)
        if project_id is not None:
            clauses.append("project_id = ?")
            params.append(project_id)
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT task_id, kilo_session_id, project_id, file_path, change_type,
                       original_content, new_content, original_hash, new_hash, status,
                       checkpoint_id, timestamp, conflict
                FROM agent_changes
                """ + where + " ORDER BY timestamp DESC, file_path ASC",
                params,
            ).fetchall()
        return [
            AgentChangeRecord(
                task_id=r[0],
                kilo_session_id=r[1],
                project_id=r[2],
                file_path=r[3],
                change_type=r[4],
                original_content=r[5],
                new_content=r[6],
                original_hash=r[7],
                new_hash=r[8],
                status=r[9],
                checkpoint_id=r[10],
                timestamp=r[11],
                conflict=bool(r[12]),
            )
            for r in rows
        ]
