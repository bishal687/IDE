"""UI tests for loading a stored session and the history dialog."""
from __future__ import annotations

import threading
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

try:
    import PySide6  # noqa: F401
except Exception:
    pytest.skip("No Qt binding available", allow_module_level=True)

from aura.agent.runtime import AgentRuntime
from aura.core.workspace import WorkspaceManager
from aura.integrations.kilo_acp import (
    ACPOption,
    AgentMessageDelta,
    PermissionRequest,
    ToolCallComplete,
    ToolCallStart,
)
from aura.integrations.kilo_cli import KiloCLI
from aura.storage.db import KiloSessionRecord, SessionRecord, Storage
from aura.tools.agent_tools import AgentTools
from aura.ui.dialogs.history_dialog import HistoryDialog, session_title
from aura.ui.qt import QTimer
from aura.ui.widgets.chat_panel import ChatPanel, KiloWorker


class _NoModel:
    async def chat(self, *args, **kwargs):
        raise AssertionError("model must not be called")


def _runtime(tmp_path: Path, storage: Storage) -> AgentRuntime:
    workspace = WorkspaceManager()
    workspace.open(tmp_path)
    return AgentRuntime(_NoModel(), AgentTools(workspace), storage=storage)


def _saved(storage: Storage, root: Path, session_id: str = "h1") -> SessionRecord:
    record = SessionRecord(
        id=session_id,
        workspace_root=str(root),
        mode="code",
        messages=[
            {"role": "system", "content": "sys"},
            {"role": "user", "content": "Fix the login bug"},
            {"role": "assistant", "content": "I patched it."},
            {"role": "tool", "content": "tests passed"},
        ],
    )
    storage.save_session(record)
    return record


def test_chat_panel_loads_saved_transcript(qapp, tmp_path: Path) -> None:
    storage = Storage(tmp_path / "state.db")
    runtime = _runtime(tmp_path, storage)
    record = _saved(storage, tmp_path)
    panel = ChatPanel(runtime)
    assert panel.load_session(record.id)
    text = panel.transcript.toPlainText()
    assert "Fix the login bug" in text
    assert "I patched it." in text
    assert panel.session.id == record.id
    assert panel.mode_combo.currentText() == "Code"
    panel.close()


def test_chat_panel_renders_kilo_acp_messages_and_tool_results(qapp, tmp_path: Path) -> None:
    runtime = _runtime(tmp_path, Storage(tmp_path / "state.db"))
    panel = ChatPanel(runtime)

    panel._on_kilo_event(
        AgentMessageDelta("kilo-session", "I will run the focused test.")
    )
    panel._on_kilo_event(
        ToolCallStart(
            "kilo-session",
            "call-1",
            "Run tests",
            {"command": "pytest"},
        )
    )
    panel._on_kilo_event(
        ToolCallComplete(
            "kilo-session",
            "call-1",
            "Run tests",
            "2 passed",
        )
    )

    transcript = panel.transcript.toPlainText()
    assert "I will run the focused test." in transcript
    assert "Run tests" in transcript
    assert "2 passed" in transcript
    panel.close()


def test_chat_panel_lists_and_selects_saved_kilo_sessions(qapp, tmp_path: Path) -> None:
    storage = Storage(tmp_path / "state.db")
    runtime = _runtime(tmp_path, storage)
    project_id = storage.get_or_create_project_id(str(tmp_path))
    storage.save_kilo_session(
        KiloSessionRecord(
            session_id="kilo-s1",
            project_id=project_id,
            project_root=str(tmp_path),
            title="Fix parser",
            status="completed",
        )
    )
    panel = ChatPanel(runtime)

    panel._refresh_kilo_session_choices()
    panel.kilo_session_combo.setCurrentIndex(1)

    assert panel.kilo_session_combo.itemText(1) == "Fix parser"
    assert panel._kilo_session_id == "kilo-s1"
    assert panel._kilo_resume_selected is True
    panel.close()


def test_kilo_permission_audit_does_not_store_raw_tool_input(
    qapp, tmp_path: Path
) -> None:
    storage = Storage(tmp_path / "state.db")
    runtime = _runtime(tmp_path, storage)
    panel = ChatPanel(runtime)
    request = PermissionRequest(
        request_id="permission-1",
        session_id="kilo-s1",
        tool_call={
            "toolCallId": "call-1",
            "kind": "terminal",
            "rawInput": {"command": "pytest --secret-value"},
        },
        options=(),
    )

    panel._audit_kilo_permission(
        request,
        ACPOption("allow-once", "Allow once", "allow_once"),
    )

    with storage._connect() as conn:
        row = conn.execute(
            "SELECT args_json, result_json, approved FROM audit_log ORDER BY id DESC LIMIT 1"
        ).fetchone()
    assert row is not None
    assert "secret-value" not in row[0]
    assert row[2] == 1
    panel.close()


def test_kilo_worker_keeps_qt_event_loop_responsive(qapp) -> None:
    class _Client:
        connected = True
        initialized = True
        auth_status = "unknown"
        on_event = None
        on_permission = None

        def get_capabilities(self):
            return SimpleNamespace(
                runtime_version="7.8.12",
                protocol_version=1,
                auth_status=False,
                auth_methods=(),
            )

        def get_auth_status(self):
            raise AssertionError("unsupported auth status must not be queried")

        def create_session(self, _cwd):
            return {"sessionId": "kilo-s1"}

        def set_model(self, _session_id, _model):
            return {"sessionId": "kilo-s1"}

        def send_prompt(self, session_id, _prompt):
            time.sleep(0.08)
            self.on_event(AgentMessageDelta(session_id, "response"))
            return SimpleNamespace(
                exit_code=0,
                session_id=session_id,
                stop_reason="end_turn",
            )

    worker = KiloWorker(
        cli=KiloCLI(),
        client=_Client(),
        prompt="hello",
        model="model",
        cwd=".",
    )
    completed: list[tuple[int, str, str]] = []
    worker.finished_ok.connect(lambda *args: completed.append(args))
    timer_fired = threading.Event()
    QTimer.singleShot(5, timer_fired.set)

    worker.start()
    deadline = time.monotonic() + 2
    while worker.isRunning() and time.monotonic() < deadline:
        qapp.processEvents()
        time.sleep(0.002)
    worker.wait(1000)
    qapp.processEvents()

    assert timer_fired.is_set()
    assert completed == [(0, "kilo-s1", "end_turn")]


def test_history_dialog_lists_and_filters(qapp, tmp_path: Path) -> None:
    storage = Storage(tmp_path / "state.db")
    _saved(storage, tmp_path, "h1")
    second = _saved(storage, tmp_path, "h2")
    second.messages[1]["content"] = "Add dark mode"
    storage.save_session(second)
    storage.save_session(SessionRecord(
        id="draft", workspace_root=str(tmp_path), mode="code",
        messages=[{"role": "system", "content": "sys"}],
    ))

    dialog = HistoryDialog(storage, str(tmp_path))
    assert dialog.table.rowCount() == 2
    assert session_title(second) == "Add dark mode"
    dialog.filter.setText("login")
    assert dialog.table.rowCount() == 1
    dialog.filter.setText("")
    dialog.close()


def test_history_dialog_empty_without_project(qapp, tmp_path: Path) -> None:
    dialog = HistoryDialog(Storage(tmp_path / "state.db"), "")
    assert dialog.table.rowCount() == 0
    assert "Open a project" in dialog.note.text()
    dialog.close()
