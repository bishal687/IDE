"""Agent workspace: task card, streaming conversation and inline approvals."""
from __future__ import annotations

import asyncio
import html as html_lib
import json
import re
import sqlite3
import time
import uuid
from pathlib import Path

from aura.agent.runtime import AgentRuntime
from aura.ai.providers.ollama import OllamaProvider
from aura.core.change_tracker import AgentChangeTracker
from aura.integrations.kilo_acp import (
    ACPEvent,
    ACPOption,
    ACPUnsupportedOperation,
    AgentMessageDelta,
    KiloACPClient,
    PermissionRequest,
    PlanUpdate,
    RuntimeErrorEvent,
    SessionStatus,
    SessionUpdate,
    TaskCancelled,
    ToolCallComplete,
    ToolCallStart,
    ToolCallUpdate,
    ToolFailure,
)
from aura.integrations.kilo_cli import KiloCLI, KiloStatus
from aura.integrations.kilo_config import KiloConfigManager, default_project_config_path
from aura.storage.db import KiloSessionRecord, TaskRecord
from aura.ui.qt import (
    QApplication,
    QCheckBox,
    QComboBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMenu,
    QMessageBox,
    QObject,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    Qt,
    QTextEdit,
    QThread,
    QTimer,
    QToolButton,
    QVBoxLayout,
    QWidget,
    Signal,
    Slot,
)
from aura.ui.theme.tokens import DARK as DEFAULT_TOKENS
from aura.ui.widgets.diff_view import DiffView


class KiloWorker(QThread):
    """Runs one Kilo turn without blocking the GUI thread."""

    line = Signal(str)
    event = Signal(object)
    status = Signal(str)
    runtime_info = Signal(object)
    client_ready = Signal(object)
    session_ready = Signal(str, str, object)
    prompt_started = Signal()
    permission_requested = Signal(object)
    permission_decided = Signal(object, str)
    finished_ok = Signal(int, str, str)
    failed = Signal(str)

    def __init__(
        self,
        cli: KiloCLI,
        client: KiloACPClient | None,
        prompt: str,
        model: str,
        cwd: str,
        session_id: str = "",
        replay_history: bool = False,
        auto_approve: bool = False,
        legacy: bool = False,
        parent: QObject | None = None,
    ) -> None:
        super().__init__(parent)
        self.cli = cli
        self.client = client
        self.prompt = prompt
        self.model = model
        self.cwd = cwd
        self.session_id = session_id
        self.replay_history = replay_history
        self.auto_approve = auto_approve
        self.legacy = legacy
        self._cancelled = False

    def cancel(self) -> None:
        self._cancelled = True
        if self.legacy:
            self.cli.cancel_current()
        elif self.client is not None:
            self.client.cancel_prompt()

    def resolve_permission(self, request_id: int | str, option_id: str | None) -> None:
        if self.client is None:
            raise RuntimeError("Kilo ACP client is not available for the permission response")
        self.client.resolve_permission(request_id, option_id)

    def _forward_event(self, event: ACPEvent) -> None:
        if not isinstance(event, PermissionRequest):
            self.event.emit(event)

    def _request_permission(self, request: PermissionRequest) -> None:
        if not self.auto_approve:
            self.permission_requested.emit(request)
            return
        option = next(
            (item for item in request.options if item.kind == "allow_once"),
            None,
        )
        selected = option.option_id if option is not None else None
        if self.client is None:
            raise RuntimeError("Kilo ACP client is not available for the permission response")
        self.client.resolve_permission(request.request_id, selected)
        if option is None:
            self.status.emit(
                f"Auto-approval cancelled: {request.title} offered no allow-once option"
            )
        else:
            self.status.emit(f"Auto-approved once: {request.title}")
        self.permission_decided.emit(request, selected or "")

    def run(self) -> None:
        try:
            if self.legacy:
                code = self.cli.run_stream(
                    self.prompt,
                    model=self.model,
                    cwd=self.cwd or None,
                    auto_approve=self.auto_approve,
                    on_line=self.line.emit,
                    cancelled=lambda: self._cancelled,
                )
                self.finished_ok.emit(code, "", f"legacy CLI exit code {code}")
                return
            client = self.client or KiloACPClient()
            self.client = client
            client.on_event = self._forward_event
            client.on_permission = self._request_permission
            if not client.connected:
                client.connect(self.cwd)
            capabilities = client.get_capabilities() if client.initialized else client.initialize()
            auth_result = client.get_auth_status() if capabilities.auth_status else None
            auth_status = client.auth_status
            if auth_result is not None and auth_status == "unknown":
                auth_status = "status returned"
            self.runtime_info.emit(
                {
                    "version": capabilities.runtime_version,
                    "protocol_version": capabilities.protocol_version,
                    "auth_status": auth_status,
                    "auth_methods": capabilities.auth_methods,
                }
            )
            self.client_ready.emit(client)
            if self._cancelled:
                self.finished_ok.emit(1, self.session_id, "cancelled")
                return
            if self.session_id:
                session = client.load_session(
                    self.session_id,
                    self.cwd,
                    replay_events=self.replay_history,
                )
                active_session_id = self.session_id
            else:
                session = client.create_session(self.cwd)
                active_session_id = str(session.get("sessionId", ""))
            if self.model:
                try:
                    session = client.set_model(active_session_id, self.model)
                except ACPUnsupportedOperation as exc:
                    self.status.emit(str(exc))
            self.session_ready.emit(
                active_session_id,
                capabilities.runtime_version,
                session,
            )
            if self._cancelled:
                self.finished_ok.emit(1, active_session_id, "cancelled")
                return
            self.prompt_started.emit()
            result = client.send_prompt(active_session_id, self.prompt)
            self.finished_ok.emit(result.exit_code, result.session_id, result.stop_reason)
        except Exception as exc:
            self.failed.emit(f"{type(exc).__name__}: {exc}")
        finally:
            if self.client is not None:
                self.client.on_event = None
                self.client.on_permission = None


class KiloDiscoveryWorker(QThread):
    """Runs Kilo availability/model probes outside the Qt GUI thread."""

    completed = Signal(object, object, object, str)

    def __init__(self, cli: KiloCLI, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self.cli = cli

    def run(self) -> None:
        try:
            status = self.cli.status(timeout=5)
            models = self.cli.free_models(timeout=10) if status.available else []
            ollama_error = ""
            ollama_models: list[str] = []
            try:
                available = asyncio.run(OllamaProvider().list_models())
                ollama_models = [f"ollama/{model.id}" for model in available]
            except Exception as exc:
                ollama_error = f"{type(exc).__name__}: {exc}"
            self.completed.emit(status, models, ollama_models, ollama_error)
        except Exception as exc:
            self.completed.emit(
                KiloStatus(False, error=f"{type(exc).__name__}: {exc}"),
                [],
                [],
                "",
            )


class _TaskInput(QPlainTextEdit):
    """Task composer. Enter sends; Shift+Enter inserts a newline."""

    submit_requested = Signal()

    def keyPressEvent(self, event) -> None:  # noqa: N802 (Qt API)
        if event.key() in (Qt.Key_Return, Qt.Key_Enter) and not (
            event.modifiers() & Qt.ShiftModifier
        ):
            self.submit_requested.emit()
            return
        super().keyPressEvent(event)


class _MessageBubble(QFrame):
    """Full-width message row with avatar + author, like Cursor/Claude."""

    # Initials shown in the avatar circle
    _AVATARS = {
        "user":      ("U", "#6C74FF"),   # accent purple
        "assistant": ("K", "#3DD68C"),   # green for KALI
        "tool":      ("⚙", "#8B8BA0"),   # grey for tools
        "error":     ("!", "#F26B6B"),   # red for errors
    }

    def __init__(
        self,
        author: str,
        body: str,
        *,
        kind: str = "assistant",
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("messageRow")
        self.kind = kind

        outer = QHBoxLayout(self)
        outer.setContentsMargins(0, 6, 0, 6)
        outer.setSpacing(12)

        # ── Avatar circle ──────────────────────────────────────────
        glyph, color = self._AVATARS.get(kind, ("?", "#8B8BA0"))
        avatar = QLabel(glyph)
        avatar.setObjectName("msgAvatar")
        avatar.setFixedSize(28, 28)
        avatar.setAlignment(Qt.AlignmentFlag.AlignCenter)
        avatar.setStyleSheet(
            f"QLabel#msgAvatar {{ background:{color}22; color:{color}; "
            f"border:1px solid {color}44; border-radius:14px; "
            f"font-size:10pt; font-weight:600; }}"
        )
        outer.addWidget(avatar, 0, Qt.AlignmentFlag.AlignTop)

        # ── Message column ─────────────────────────────────────────
        col = QVBoxLayout()
        col.setContentsMargins(0, 0, 0, 0)
        col.setSpacing(4)

        # Author row
        meta = QHBoxLayout()
        meta.setContentsMargins(0, 0, 0, 0)
        meta.setSpacing(8)
        self.author = QLabel(author)
        self.author.setObjectName("messageAuthor")
        meta.addWidget(self.author)
        self.time_label = QLabel(time.strftime("%H:%M"))
        self.time_label.setObjectName("messageTime")
        meta.addWidget(self.time_label)
        meta.addStretch(1)
        col.addLayout(meta)

        # Body — always full width, no bubble box for assistant
        self.bubble = QFrame()
        self.bubble.setObjectName("messageBubble")
        self.bubble.setProperty("kind", kind)
        self._layout = QVBoxLayout(self.bubble)
        self._layout.setContentsMargins(0 if kind == "assistant" else 12,
                                        0 if kind == "assistant" else 8,
                                        0 if kind == "assistant" else 12,
                                        0 if kind == "assistant" else 8)
        self._layout.setSpacing(4)

        self.body = QLabel(body)
        self.body.setObjectName("messageBody")
        self.body.setWordWrap(True)
        self.body.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.body.setTextFormat(Qt.TextFormat.PlainText)
        self.body.setVisible(bool(body))
        self._layout.addWidget(self.body)

        col.addWidget(self.bubble)
        outer.addLayout(col, 1)

    def set_text(self, text: str) -> None:
        self.body.setVisible(bool(text))
        self.body.setText(text)

    def append_text(self, text: str) -> None:
        self.body.setVisible(True)
        self.body.setText(self.body.text() + text)

    def add_widget(self, widget: QWidget) -> None:
        self._layout.addWidget(widget)


class _CodeBlock(QFrame):
    def __init__(self, title: str, text: str, *, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("codeBlock")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        # Title bar
        title_bar = QFrame()
        title_bar.setObjectName("codeBlockTitleBar")
        title_row = QHBoxLayout(title_bar)
        title_row.setContentsMargins(12, 6, 12, 6)
        title_row.setSpacing(0)
        self.title = QLabel(title)
        self.title.setObjectName("codeBlockTitle")
        title_row.addWidget(self.title)
        title_row.addStretch(1)
        layout.addWidget(title_bar)
        # Code area
        self.editor = QTextEdit()
        self.editor.setReadOnly(True)
        self.editor.setPlainText(text)
        self.editor.setMinimumHeight(80)
        self.editor.setMaximumHeight(260)
        self.editor.setLineWrapMode(QTextEdit.LineWrapMode.NoWrap)
        layout.addWidget(self.editor)


class AgentWorker(QObject):
    delta = Signal(str)
    status = Signal(str)
    tool_call = Signal(str, str)
    tool_result = Signal(str, str)
    approval_requested = Signal(str, str, str, str, str)
    finished = Signal(str)
    failed = Signal(str)

    def __init__(self, runtime: AgentRuntime, session_id: str, text: str) -> None:
        super().__init__()
        self.runtime = runtime
        self.session_id = session_id
        self.text = text

    @Slot()
    def run(self) -> None:
        try:
            result = asyncio.run(self._run())
            self.finished.emit(result)
        except Exception as exc:
            self.failed.emit(f"{type(exc).__name__}: {exc}")

    async def _run(self) -> str:
        return await self.runtime.run(
            self.session_id,
            self.text,
            on_delta=lambda d: self.delta.emit(d),
            on_status=lambda s: self.status.emit(s),
            on_tool=lambda n, a: self.tool_call.emit(n, str(a)[:800]),
            on_tool_result=lambda n, r: self.tool_result.emit(n, str(r)[:1200]),
            on_approval=(
                lambda aid, n, a, old, new: self.approval_requested.emit(
                    aid, n, str(a)[:1200], old, new
                )
            ),
        )


class ChatPanel(QWidget):
    # Emitted after a run completes so the shell can refresh token/cost totals.
    run_finished = Signal()
    agent_changes_updated = Signal()
    agent_files_changed = Signal(object)
    # Real agent events for the execution timeline: (phase, title, detail).
    activity = Signal(str, str, str)
    # Short status text for the header.
    status_changed = Signal(str)

    def __init__(self, runtime: AgentRuntime, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.runtime = runtime
        self.session = self.runtime.create_session()
        self._thread: QThread | None = None
        self._worker: AgentWorker | None = None
        self._tokens = DEFAULT_TOKENS
        self._task_started: float | None = None
        self._pending_approval: str | None = None
        self._cancel_requested = False
        self._kilo = KiloCLI()
        self._kilo_discovery_worker: KiloDiscoveryWorker | None = None
        self._kilo_discovery_status: KiloStatus | None = None
        self._kilo_pending_prompt = ""
        self._kilo_worker: KiloWorker | None = None
        self._kilo_acp_client: KiloACPClient | None = None
        self._kilo_session_id = ""
        self._kilo_session_cwd = ""
        self._kilo_task_cwd = ""
        self._kilo_task_title = ""
        self._kilo_project_id = ""
        self._kilo_session_root = ""
        self._kilo_runtime_version = ""
        self._kilo_resume_selected = False
        self._kilo_replay_agent_open = False
        self._kilo_replay_user_open = False
        self._kilo_prompt_rendered = False
        self._kilo_tool_titles: dict[str, str] = {}
        self._kilo_models_loaded = False
        self._change_tracker = AgentChangeTracker(
            runtime.storage,
        )
        self._kilo_task_id = ""
        self._build_ui()
        self._timer = QTimer(self)
        self._timer.setInterval(1000)
        self._timer.timeout.connect(self._update_elapsed)
        app = QApplication.instance()
        if app is not None:
            app.aboutToQuit.connect(self._shutdown_kilo_client)

    # -- construction --------------------------------------------------
    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        # ── Top bar: Agent selector pill + Mode + Status ──────────────
        top_bar = QFrame()
        top_bar.setObjectName("chatHeaderBar")
        top_bar.setFixedHeight(44)
        tbl = QHBoxLayout(top_bar)
        tbl.setContentsMargins(14, 0, 14, 0)
        tbl.setSpacing(8)

        # Agent + model selector as a single popup menu button
        self.agent_btn = QToolButton()
        self.agent_btn.setObjectName("headerPill")
        self.agent_btn.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        self.agent_btn.setText("Kilo CLI  ▾")
        self.agent_btn.setToolTip("Agent, model and options")
        self._agent_menu = QMenu(self.agent_btn)

        # Agent sub-menu
        agent_section = self._agent_menu.addAction("── Agent ──")
        agent_section.setEnabled(False)
        self._action_kilo = self._agent_menu.addAction("Kilo CLI")
        self._action_kilo.setCheckable(True)
        self._action_kilo.setChecked(True)
        self._action_runtime = self._agent_menu.addAction("KALI Runtime")
        self._action_runtime.setCheckable(True)
        from aura.ui.qt import QActionGroup
        ag = QActionGroup(self)
        ag.setExclusive(True)
        ag.addAction(self._action_kilo)
        ag.addAction(self._action_runtime)
        self._action_kilo.triggered.connect(lambda: self._set_agent("kilo"))
        self._action_runtime.triggered.connect(lambda: self._set_agent("runtime"))

        self._agent_menu.addSeparator()

        # Auto-approve toggle
        self._action_auto_approve = self._agent_menu.addAction("Auto-approve permissions")
        self._action_auto_approve.setCheckable(True)
        self._action_auto_approve.setToolTip(
            "Automatically approve Kilo ACP permission requests. "
            "Kilo runs tools with its own OS permissions; KALI rules do not govern them."
        )

        # Kilo session section
        self._agent_menu.addSeparator()
        self._kilo_session_header = self._agent_menu.addAction("── Session ──")
        self._kilo_session_header.setEnabled(False)
        self._kilo_new_session_action = self._agent_menu.addAction("New Kilo session")
        self._kilo_new_session_action.setCheckable(True)
        self._kilo_new_session_action.setChecked(True)

        self.agent_btn.setMenu(self._agent_menu)
        tbl.addWidget(self.agent_btn)

        # Kilo model selector — compact, shown only when in Kilo mode
        self.kilo_model = QComboBox()
        self.kilo_model.setObjectName("headerPill")
        self.kilo_model.setToolTip("Model")
        self.kilo_model.setVisible(False)
        self.kilo_model.setMinimumWidth(110)
        self.kilo_model.setMaximumWidth(160)
        tbl.addWidget(self.kilo_model)

        tbl.addStretch(1)

        # Mode selector
        self.mode_combo = QComboBox()
        self.mode_combo.setObjectName("headerPill")
        self.mode_combo.addItems(["Code", "Plan", "Ask", "Debug"])
        self.mode_combo.setCurrentText(self.session.mode.label)
        self.mode_combo.currentTextChanged.connect(self._on_mode_changed)
        self.mode_combo.setToolTip("Agent mode")
        tbl.addWidget(self.mode_combo)

        # Status chip
        self.status_label = QLabel("Ready")
        self.status_label.setObjectName("chip")
        self.status_label.setProperty("state", "idle")
        self.status_label.setToolTip(self._active_model_tooltip())
        tbl.addWidget(self.status_label)

        layout.addWidget(top_bar)

        # Wire agent combo data attributes expected by the rest of the class
        # We keep these hidden combo widgets for API compat but drive them from the menu
        self.kilo_session_combo = QComboBox()
        self.kilo_session_combo.setVisible(False)
        self.kilo_session_combo.addItem("New Kilo session", "")
        self.kilo_session_combo.currentIndexChanged.connect(self._on_kilo_session_selected)

        self.kilo_auto_approve = QCheckBox()
        self.kilo_auto_approve.setVisible(False)
        # Sync checkbox ↔ menu action
        self._action_auto_approve.toggled.connect(self.kilo_auto_approve.setChecked)
        self.kilo_auto_approve.toggled.connect(self._action_auto_approve.setChecked)

        self.agent_combo = QComboBox()
        self.agent_combo.addItem("Kilo CLI", "kilo")
        self.agent_combo.addItem("KALI Runtime", "runtime")
        self.agent_combo.setVisible(False)
        default_agent = "runtime" if self._configured_local_runtime() else "kilo"
        default_index = self.agent_combo.findData(default_agent)
        if default_index >= 0:
            self.agent_combo.setCurrentIndex(default_index)
        self.agent_combo.currentIndexChanged.connect(self._on_agent_changed)

        self._on_agent_changed(self.agent_combo.currentIndex())

        # ── Task card ─────────────────────────────────────────────────
        self.task_card = self._build_task_card()
        self.task_card.setVisible(False)
        layout.addWidget(self.task_card)

        # ── Message feed ──────────────────────────────────────────────
        self.chat_scroll = QScrollArea()
        self.chat_scroll.setWidgetResizable(True)
        self.chat_scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.chat_scroll.setMinimumHeight(220)
        self.chat_scroll.setObjectName("chatScroll")
        self.chat_body = QWidget()
        self.chat_body.setObjectName("chatBody")
        self.chat_layout = QVBoxLayout(self.chat_body)
        self.chat_layout.setContentsMargins(16, 16, 16, 16)
        self.chat_layout.setSpacing(12)
        self.chat_layout.addStretch(1)
        self.chat_scroll.setWidget(self.chat_body)
        layout.addWidget(self.chat_scroll, 1)

        self.transcript = QTextEdit()
        self.transcript.setReadOnly(True)
        self.transcript.setVisible(False)
        self._current_response_start = ""
        self._stream_buffer = ""
        self._active_assistant: _MessageBubble | None = None

        self.empty_state = QLabel(
            "Ask KALI to build, fix, or explain code.\n"
            "Open a project and choose a model to start."
        )
        self.empty_state.setObjectName("emptyState")
        self.empty_state.setWordWrap(True)
        self.empty_state.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.chat_layout.insertWidget(0, self.empty_state)

        # ── Approval card ─────────────────────────────────────────────
        self.approval_card = self._build_approval_card()
        self.approval_card.setVisible(False)
        layout.addWidget(self.approval_card)

        # ── Composer ─────────────────────────────────────────────────
        composer_wrapper = QWidget()
        composer_wrapper.setObjectName("chatComposerWrapper")
        wrapper_layout = QVBoxLayout(composer_wrapper)
        wrapper_layout.setContentsMargins(12, 6, 12, 12)
        wrapper_layout.setSpacing(0)

        composer = QFrame()
        composer.setObjectName("chatComposer")
        composer_layout = QVBoxLayout(composer)
        composer_layout.setContentsMargins(14, 10, 14, 10)
        composer_layout.setSpacing(8)

        self.input = _TaskInput()
        self.input.setObjectName("chatInput")
        self.input.setPlaceholderText("Message KALI…  (Enter to send, Shift+Enter for newline)")
        self.input.setMaximumHeight(120)
        self.input.setMinimumHeight(56)
        self.input.submit_requested.connect(self.send_message)
        composer_layout.addWidget(self.input)

        bottom_row = QHBoxLayout()
        bottom_row.setContentsMargins(0, 0, 0, 0)
        bottom_row.setSpacing(6)
        hint = QLabel("KALI can inspect files, edit code, run commands, and use Kilo CLI.")
        hint.setObjectName("chatHint")
        bottom_row.addWidget(hint, 1)

        self.clear_btn = QPushButton("New chat")
        self.clear_btn.setProperty("secondary", True)
        self.clear_btn.setObjectName("compactButton")
        self.clear_btn.clicked.connect(self.clear_chat)
        bottom_row.addWidget(self.clear_btn)

        self.cancel_btn = QPushButton("Stop")
        self.cancel_btn.setProperty("secondary", True)
        self.cancel_btn.setObjectName("compactButton")
        self.cancel_btn.clicked.connect(self.cancel)
        self.cancel_btn.setEnabled(False)
        bottom_row.addWidget(self.cancel_btn)

        self.send_btn = QPushButton("Send  ↵")
        self.send_btn.setProperty("primary", True)
        self.send_btn.setObjectName("compactButton")
        self.send_btn.clicked.connect(self.send_message)
        bottom_row.addWidget(self.send_btn)

        composer_layout.addLayout(bottom_row)
        wrapper_layout.addWidget(composer)
        layout.addWidget(composer_wrapper)

        self.result_card = self._build_result_card()
        self.result_card.setVisible(False)
        layout.addWidget(self.result_card)

    def _set_agent(self, key: str) -> None:
        """Switch agent via the popup menu, keeping the hidden combo in sync."""
        idx = self.agent_combo.findData(key)
        if idx >= 0:
            self.agent_combo.setCurrentIndex(idx)
        label = "Kilo CLI" if key == "kilo" else "KALI Runtime"
        self.agent_btn.setText(f"{label}  ▾")
        self.kilo_model.setVisible(key == "kilo")

    def _build_task_card(self) -> QFrame:
        card = QFrame()
        card.setObjectName("taskCard")
        layout = QVBoxLayout(card)
        layout.setContentsMargins(14, 10, 14, 10)
        layout.setSpacing(6)
        top = QHBoxLayout()
        top.setSpacing(8)
        # Running indicator dot
        dot = QLabel("●")
        dot.setObjectName("taskDot")
        dot.setStyleSheet("QLabel#taskDot { color: #6C74FF; font-size: 8pt; }")
        top.addWidget(dot)
        self.task_title = QLabel()
        self.task_title.setObjectName("taskTitleLabel")
        self.task_title.setWordWrap(True)
        self.task_title.setStyleSheet("QLabel#taskTitleLabel { font-weight: 600; font-size: 10pt; }")
        top.addWidget(self.task_title, 1)
        self.task_state = QLabel("Running")
        self.task_state.setObjectName("chip")
        self.task_state.setProperty("state", "busy")
        top.addWidget(self.task_state)
        layout.addLayout(top)
        self.task_meta = QLabel("0s")
        self.task_meta.setObjectName("taskMeta")
        layout.addWidget(self.task_meta)
        return card

    def _build_result_card(self) -> QFrame:
        card = QFrame()
        card.setObjectName("resultCard")
        layout = QVBoxLayout(card)
        layout.setContentsMargins(14, 12, 14, 12)
        layout.setSpacing(6)
        top = QHBoxLayout()
        top.setSpacing(8)
        check = QLabel("✓")
        check.setStyleSheet("color: #3DD68C; font-size: 11pt; font-weight: 700;")
        top.addWidget(check)
        self.result_title = QLabel("Task complete")
        self.result_title.setStyleSheet("font-weight: 600; font-size: 10pt;")
        top.addWidget(self.result_title, 1)
        layout.addLayout(top)
        self.result_detail = QLabel("")
        self.result_detail.setWordWrap(True)
        self.result_detail.setObjectName("taskMeta")
        layout.addWidget(self.result_detail)
        self.result_files = QLabel("")
        self.result_files.setObjectName("taskMeta")
        self.result_files.setWordWrap(True)
        layout.addWidget(self.result_files)
        self.restore_btn = QPushButton("Restore backups")
        self.restore_btn.setProperty("secondary", True)
        self.restore_btn.setObjectName("compactButton")
        self.restore_btn.setToolTip("Restore the files this task changed from its backups")
        self.restore_btn.clicked.connect(self._restore_changes)
        layout.addWidget(self.restore_btn)
        return card

    def _build_approval_card(self) -> QFrame:
        card = QFrame()
        card.setObjectName("approvalCard")
        layout = QVBoxLayout(card)
        layout.setContentsMargins(14, 12, 14, 12)
        layout.setSpacing(8)
        top = QHBoxLayout()
        top.setSpacing(8)
        warn = QLabel("⚠")
        warn.setStyleSheet("color: #F5A623; font-size: 13pt;")
        top.addWidget(warn)
        heading = QLabel("Approval required")
        heading.setObjectName("approvalTitle")
        top.addWidget(heading, 1)
        layout.addLayout(top)
        self.approval_detail = QLabel()
        self.approval_detail.setWordWrap(True)
        self.approval_detail.setObjectName("taskMeta")
        layout.addWidget(self.approval_detail)
        self.approval_diff = DiffView()
        layout.addWidget(self.approval_diff)
        buttons = QHBoxLayout()
        buttons.setSpacing(8)
        approve = QPushButton("Approve")
        approve.setProperty("primary", True)
        approve.setObjectName("compactButton")
        approve.clicked.connect(lambda: self._resolve_approval(True))
        deny = QPushButton("Deny")
        deny.setProperty("danger", True)
        deny.setObjectName("compactButton")
        deny.clicked.connect(lambda: self._resolve_approval(False))
        buttons.addWidget(approve)
        buttons.addWidget(deny)
        buttons.addStretch()
        layout.addLayout(buttons)
        return card

    # -- theme ---------------------------------------------------------
    def apply_theme(self, tokens: dict) -> None:
        self._tokens = tokens
        self.status_label.setStyleSheet(f"color:{tokens['text_muted']};")
        self.task_meta.setStyleSheet(f"color:{tokens['text_muted']};")
        self.task_title.setStyleSheet(f"color:{tokens['text']}; font-weight:600;")
        self.approval_diff.apply_theme(tokens)

    # -- task lifecycle ------------------------------------------------
    def _on_mode_changed(self, label: str) -> None:
        self.runtime.set_mode(self.session.id, label.lower())

    def _configured_local_runtime(self) -> bool:
        config = getattr(getattr(self.runtime, "model_manager", None), "config", None)
        ai = getattr(config, "ai", None)
        provider = str(getattr(ai, "provider", "") or "").lower()
        return provider in {"ollama", "ollama_v1", "llamacpp"}

    def _active_model_tooltip(self) -> str:
        config = getattr(getattr(self.runtime, "model_manager", None), "config", None)
        ai = getattr(config, "ai", None)
        if ai is None:
            return "No model configured"
        provider = str(getattr(ai, "provider", "") or "")
        model = str(getattr(ai, "model_name", "") or getattr(ai, "model_path", "") or "")
        local_only = bool(getattr(ai, "local_only", False))
        role = str(getattr(ai, "role_coding_agent", "") or "").strip()
        parts = [f"Provider: {provider or 'unknown'}", f"Model: {model or 'none'}"]
        if role:
            parts.append(f"Coding role: {role}")
        if local_only:
            parts.append("Local-only")
        return " | ".join(parts)

    def refresh_runtime_state(self) -> None:
        self.status_label.setToolTip(self._active_model_tooltip())
        self._set_status("Ready")

    def _on_agent_changed(self, _index: int) -> None:
        kilo = self.agent_combo.currentData() == "kilo"
        self.kilo_model.setVisible(kilo)
        self.kilo_session_combo.setVisible(kilo)
        self.kilo_auto_approve.setVisible(kilo)
        self.mode_combo.setEnabled(not kilo)
        self.mode_combo.setVisible(not kilo)
        if kilo:
            self._refresh_kilo_session_choices()
            self._start_kilo_discovery()

    def _start_kilo_discovery(self) -> None:
        if self._kilo_discovery_status is not None or self._kilo_discovery_worker is not None:
            return
        self._set_status("Checking Kilo installation...")
        worker = KiloDiscoveryWorker(self._kilo, self)
        worker.completed.connect(self._on_kilo_discovery_complete)
        worker.finished.connect(worker.deleteLater)
        worker.finished.connect(self._cleanup_kilo_discovery)
        self._kilo_discovery_worker = worker
        worker.start()

    @Slot(object, object, object, str)
    def _on_kilo_discovery_complete(
        self,
        status: KiloStatus,
        models: list[str],
        ollama_models: list[str],
        ollama_error: str,
    ) -> None:
        self._kilo_discovery_status = status
        self._kilo_models_loaded = True
        if self.kilo_model.count() == 0:
            self.kilo_model.addItem("Kilo auto free", "kilo/kilo-auto/free")
        present = {self.kilo_model.itemData(i) for i in range(self.kilo_model.count())}
        for name in models:
            if name not in present and name != "kilo/kilo-auto/free":
                self.kilo_model.addItem(name, name)
        for model_id in ollama_models:
            if model_id not in present:
                model_name = model_id.removeprefix("ollama/")
                self.kilo_model.addItem(f"Local Ollama · {model_name}", model_id)
        # Prefer the configured local coding model when present.
        preferred = ""
        try:
            cfg = getattr(getattr(self.runtime, "model_manager", None), "config", None)
            ai = getattr(cfg, "ai", None)
            model = str(getattr(ai, "model_name", "") or getattr(ai, "model_path", "") or "").strip()
            if model:
                preferred = model if model.startswith("ollama/") else f"ollama/{model}"
        except Exception:
            preferred = ""
        if preferred:
            idx = self.kilo_model.findData(preferred)
            if idx >= 0:
                self.kilo_model.setCurrentIndex(idx)
        elif ollama_models and self.kilo_model.currentData() == "kilo/kilo-auto/free":
            local_index = self.kilo_model.findData(ollama_models[0])
            if local_index >= 0:
                self.kilo_model.setCurrentIndex(local_index)
        prompt = self._kilo_pending_prompt
        self._kilo_pending_prompt = ""
        if prompt:
            self.send_btn.setEnabled(True)
            self._start_kilo_task(prompt, status)
        elif status.available:
            self._set_status(
                "Kilo ready"
                if not ollama_error
                else f"Kilo ready; local Ollama unavailable: {ollama_error}"
            )
        else:
            self._set_status(
                "Kilo unavailable"
                if not ollama_error
                else f"Kilo unavailable; local Ollama unavailable: {ollama_error}"
            )

    @Slot()
    def _cleanup_kilo_discovery(self) -> None:
        self._kilo_discovery_worker = None

    def _kilo_model_id(self) -> str:
        data = self.kilo_model.currentData()
        return str(data) if data else "kilo/kilo-auto/free"

    def _ollama_base_url(self) -> str:
        config = getattr(getattr(self.runtime, "model_manager", None), "config", None)
        ai = getattr(config, "ai", None)
        base = str(getattr(ai, "base_url", "") or "").strip() or "http://127.0.0.1:11434"
        base = base.rstrip("/")
        if base.lower().endswith("/v1"):
            base = base[:-3].rstrip("/")
        return base or "http://127.0.0.1:11434"

    def _ollama_v1_base_url(self) -> str:
        return self._ollama_base_url().rstrip("/") + "/v1"

    def _ensure_kilo_ollama_config(self, root: Path, model_id: str) -> str:
        """Check project Kilo config for the selected local Ollama model.

        Safety: does not write config automatically. User must apply changes from
        Local Models / Model Settings.
        """
        if not model_id.startswith("ollama/"):
            return ""
        model_name = model_id.removeprefix("ollama/")
        config_path = default_project_config_path(root)
        manager = KiloConfigManager(config_path)
        try:
            state = manager.inspect_local_ollama()
        except Exception:
            state = {}
        expected_model = f"ollama/{model_name}"
        expected_base = self._ollama_v1_base_url().rstrip("/")
        actual_model = str(state.get("model") or "")
        actual_base = str(state.get("base_url") or "").rstrip("/")
        if actual_model == expected_model and actual_base == expected_base:
            return ""
        return (
            f"Local Ollama model selected ({expected_model}) but Kilo config is not configured for it. "
            f"Use Local Models > Apply to Kilo config (target: {config_path.name})."
        )

    def _refresh_kilo_session_choices(self, selected_id: str = "") -> None:
        storage = self.runtime.storage
        root = self.runtime.workspace.root
        self.kilo_session_combo.blockSignals(True)
        self.kilo_session_combo.clear()
        self.kilo_session_combo.addItem("New Kilo session", "")
        self._kilo_project_id = ""
        if storage is None or root is None:
            self._kilo_session_root = str(root) if root is not None else ""
            self.kilo_session_combo.setEnabled(False)
            self.kilo_session_combo.blockSignals(False)
            return
        try:
            self._kilo_session_root = str(root)
            self._kilo_project_id = storage.get_or_create_project_id(str(root))
            records = storage.list_kilo_sessions(self._kilo_project_id)
        except (OSError, sqlite3.Error) as exc:
            self.kilo_session_combo.setEnabled(False)
            self.kilo_session_combo.blockSignals(False)
            self._append_html(
                f"<pre>[Kilo session storage error] {_esc(str(exc))}</pre>"
            )
            return
        self.kilo_session_combo.setEnabled(True)
        for record in records:
            title = record.title or "Untitled Kilo session"
            self.kilo_session_combo.addItem(title, record.session_id)
        index = self.kilo_session_combo.findData(selected_id) if selected_id else 0
        self.kilo_session_combo.setCurrentIndex(max(index, 0))
        self.kilo_session_combo.blockSignals(False)

    @Slot(int)
    def _on_kilo_session_selected(self, index: int) -> None:
        if index < 0:
            return
        session_id = str(self.kilo_session_combo.itemData(index) or "")
        root = self.runtime.workspace.root
        if not session_id or root is None:
            self._kilo_session_id = ""
            self._kilo_session_cwd = ""
            self._kilo_resume_selected = False
            return
        self._kilo_session_id = session_id
        self._kilo_session_cwd = str(root)
        self._kilo_resume_selected = True
        self._set_status("Kilo session selected")

    @Slot(object)
    def _on_kilo_client_ready(self, client: KiloACPClient) -> None:
        self._kilo_acp_client = client

    @Slot(object)
    def _on_kilo_runtime_info(self, info: dict) -> None:
        version = str(info.get("version", ""))
        self._kilo_runtime_version = version
        auth_status = str(info.get("auth_status", "unknown"))
        auth_methods = info.get("auth_methods", ())
        hint = ""
        terminal_auth = any(
            getattr(method, "kind", "").lower() == "terminal" for method in auth_methods
        )
        if auth_status == "unauthenticated":
            hint = "Run `kilo auth login` in a terminal, then retry."
        elif auth_status == "unknown" and terminal_auth:
            hint = "Use `kilo auth login` in a terminal if Kilo reports that authentication is required."
        label = f"Kilo {version or 'connected'} · ACP v1 · Auth: {auth_status}"
        self._set_status(label)
        self.status_label.setToolTip(hint or "Authentication is only reported when Kilo exposes its status.")

    @Slot(str)
    def _on_kilo_status(self, status: str) -> None:
        self._append_html(f"<pre>[Kilo] {_esc(status)}</pre>")

    @Slot()
    def _on_kilo_prompt_started(self) -> None:
        self._render_kilo_prompt()

    def _render_kilo_prompt(self) -> None:
        if self._kilo_prompt_rendered:
            return
        if self._kilo_replay_agent_open or self._kilo_replay_user_open:
            self._append_html("<br><hr>")
        self._kilo_replay_agent_open = False
        self._kilo_replay_user_open = False
        self._append_html(
            f"<b>You</b><br><pre style='white-space:pre-wrap'>{_esc(self._kilo_task_title)}</pre>"
        )
        self._append_html("<b>Kilo</b><br>")
        self._kilo_replay_agent_open = True
        self._kilo_prompt_rendered = True

    def _render_kilo_prompt_without_agent(self) -> None:
        if self._kilo_prompt_rendered:
            return
        if self._kilo_replay_agent_open or self._kilo_replay_user_open:
            self._append_html("<br><hr>")
        self._kilo_replay_agent_open = False
        self._kilo_replay_user_open = False
        self._append_html(
            f"<b>You</b><br><pre style='white-space:pre-wrap'>{_esc(self._kilo_task_title)}</pre>"
        )
        self._kilo_prompt_rendered = True

    def _send_kilo(self, text: str) -> None:
        status = self._kilo_discovery_status
        if status is None:
            if self._kilo_pending_prompt:
                return
            self._kilo_pending_prompt = text
            self.input.clear()
            self.send_btn.setEnabled(False)
            self._start_kilo_discovery()
            return
        self._start_kilo_task(text, status)

    def _start_kilo_task(self, text: str, status: KiloStatus) -> None:
        if not status.available:
            self._set_status("Kilo unavailable")
            self._append_html(
                f"<b>Kilo</b><br><pre>{_esc(status.error or 'Kilo CLI could not start.')}"
                "\nInstall or repair Kilo, then retry. KALI does not install or sign in to Kilo.</pre>"
            )
            self.input.setPlainText(text)
            self.send_btn.setEnabled(True)
            return

        selected_model = self._kilo_model_id()
        if selected_model.startswith("ollama/"):
            try:
                import httpx
                with httpx.Client(base_url=self._ollama_base_url(), timeout=2.0) as client:
                    resp = client.get("/api/tags")
                    resp.raise_for_status()
                    names = {m.get("name") for m in (resp.json() or {}).get("models", []) if isinstance(m, dict)}
                wanted = selected_model.removeprefix("ollama/")
                if wanted not in names:
                    self._append_html(
                        f"<pre style='color:{self._tokens['error']}'>"
                        f"Local Ollama model '{_esc(wanted)}' is not installed. "
                        f"Run `ollama pull {_esc(wanted)}` or pick an installed model.</pre>"
                    )
                    self._record_kilo_error(f"Ollama model not installed: {wanted}")
                    self._set_status("Ollama model missing")
                    self.input.setPlainText(text)
                    self.send_btn.setEnabled(True)
                    return
            except Exception as exc:
                self._append_html(
                    f"<pre style='color:{self._tokens['error']}'>"
                    f"Cannot reach local Ollama at {_esc(self._ollama_base_url())}. "
                    f"Start Ollama (`ollama serve`) before using a local Kilo model. {_esc(str(exc))}</pre>"
                )
                self._record_kilo_error(f"Ollama unreachable: {exc}")
                self._set_status("Ollama unavailable")
                self.input.setPlainText(text)
                self.send_btn.setEnabled(True)
                return
        root = self.runtime.workspace.root
        if root is None:
            self._set_status("Open a project first")
            return
        project_id = ""
        if self.runtime.storage is not None:
            try:
                project_id = self.runtime.storage.get_or_create_project_id(str(root))
            except (OSError, sqlite3.Error):
                project_id = ""
        self._kilo_project_id = project_id
        use_legacy = not status.acp_supported
        if use_legacy:
            answer = QMessageBox.warning(
                self,
                "ACP is unavailable",
                f"Kilo {status.version} does not expose ACP. Continue with the legacy text runner?\n\n"
                "Legacy mode cannot show structured tool events or route per-action ACP permission "
                "requests through KALI. Kilo still runs with its own process permissions.",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            )
            if answer != QMessageBox.StandardButton.Yes:
                self.input.setPlainText(text)
                return
            self._kilo_session_id = ""
            self._kilo_session_cwd = ""
            self._kilo_resume_selected = False
            self.kilo_session_combo.setCurrentIndex(0)
        if self.kilo_auto_approve.isChecked():
            answer = QMessageBox.warning(
                self,
                "Run Kilo with automatic tool approval?",
                "Kilo will run file and command tools without asking for each action.\n\n"
                f"Working directory: {root}\n\n"
                "The selected model provider may receive the prompt and project context. "
                "KALI's workspace checks, approval rules, and file backups do not cover "
                "Kilo's own tools or commands. Continue only if you trust this task and project.",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            )
            if answer != QMessageBox.StandardButton.Yes:
                self.input.setPlainText(text)
                return
        self._kilo_task_id = uuid.uuid4().hex[:12]
        if self.runtime.storage is not None:
            now = time.time()
            self.runtime.storage.save_task(
                TaskRecord(
                    id=self._kilo_task_id,
                    session_id=self.session.id,
                    workspace_root=str(root),
                    title=text,
                    description=text,
                    state="running",
                    mode="kilo",
                    started_at=now,
                    updated_at=now,
                )
            )
        self._change_tracker.start_task(
            root,
            task_id=self._kilo_task_id,
            kilo_session_id=self._kilo_session_id,
            project_id=project_id,
        )
        if self._kilo_session_root != str(root):
            self._refresh_kilo_session_choices()
        self.input.clear()
        self.task_card.setVisible(True)
        self.result_card.setVisible(False)
        self._cancel_requested = False
        self.task_title.setText(text)
        self.task_state.setText("Running")
        self.task_state.setProperty("state", "busy")
        self.task_state.style().unpolish(self.task_state)
        self.task_state.style().polish(self.task_state)
        self._task_started = time.monotonic()
        self.task_meta.setText("0s")
        self._timer.start()
        self._kilo_tool_titles.clear()
        self._kilo_task_cwd = str(root)
        self._kilo_task_title = text
        self._kilo_replay_agent_open = False
        self._kilo_replay_user_open = False
        self._kilo_prompt_rendered = False
        if use_legacy:
            self._append_html(
                f"<b>You</b><br><pre style='white-space:pre-wrap'>{_esc(text)}</pre>"
            )
            self._kilo_prompt_rendered = True
        interface = "Kilo CLI (legacy text)" if use_legacy else "Kilo ACP"
        self._append_html(
            f"<b>{interface}</b> v{_esc(status.version)} — {_esc(self._kilo_model_id())}<br>"
        )
        self.send_btn.setEnabled(False)
        self.cancel_btn.setEnabled(True)
        self._set_status("Kilo CLI running..." if use_legacy else "Kilo ACP running...")
        self.activity.emit("start", "Kilo task started", self._kilo_model_id())

        session_id = (
            self._kilo_session_id
            if self._kilo_session_cwd == self._kilo_task_cwd
            else ""
        )
        replay_history = bool(session_id and self._kilo_resume_selected and not use_legacy)
        if replay_history:
            self.transcript.clear()
            self._kilo_replay_agent_open = False
            self._kilo_replay_user_open = False
        selected_model = self._kilo_model_id()
        try:
            config_note = self._ensure_kilo_ollama_config(root, selected_model)
        except Exception as exc:
            self._append_html(
                f"<i style='color:{self._tokens['warning']}'>"
                f"{_esc(f'Kilo config check failed: {type(exc).__name__}: {exc}')}</i><br>"
            )
            config_note = ""
        if config_note:
            self._append_html(
                f"<i style='color:{self._tokens['text_muted']}'>{_esc(config_note)}</i><br>"
            )

        worker = KiloWorker(
            self._kilo,
            self._kilo_acp_client,
            text,
            selected_model,
            str(root),
            session_id=session_id,
            replay_history=replay_history,
            auto_approve=self.kilo_auto_approve.isChecked(),
            legacy=use_legacy,
            parent=self,
        )
        worker.line.connect(self._on_kilo_line)
        worker.event.connect(self._on_kilo_event)
        worker.session_ready.connect(self._on_kilo_session_ready)
        worker.runtime_info.connect(self._on_kilo_runtime_info)
        worker.client_ready.connect(self._on_kilo_client_ready)
        worker.prompt_started.connect(self._on_kilo_prompt_started)
        worker.status.connect(self._on_kilo_status)
        worker.permission_requested.connect(self._on_kilo_permission)
        worker.permission_decided.connect(self._on_kilo_permission_decided)
        worker.finished_ok.connect(self._on_kilo_done)
        worker.failed.connect(self._on_kilo_failed)
        worker.finished.connect(self._cleanup_kilo_worker)
        worker.finished.connect(worker.deleteLater)
        self._kilo_worker = worker
        worker.start()

    @Slot(str)
    def _on_kilo_line(self, line: str) -> None:
        self._append_html(
            f"<pre style='white-space:pre-wrap;color:{self._tokens['text']}'>{_esc(line)}</pre>"
        )

    @Slot(object)
    def _on_kilo_event(self, event: ACPEvent) -> None:
        if isinstance(event, AgentMessageDelta):
            if event.replayed and self._kilo_replay_user_open:
                self._kilo_replay_user_open = False
            if event.replayed and not self._kilo_replay_agent_open:
                self._kilo_replay_agent_open = True
            if self._active_assistant is None or getattr(self._active_assistant, "kind", "") != "assistant":
                self._active_assistant = self._add_bubble("Kilo", "", kind="assistant")
            self._active_assistant.append_text(event.text)
            self._stream_buffer += event.text
            cursor = self.transcript.textCursor()
            cursor.movePosition(cursor.MoveOperation.End)
            cursor.insertText(event.text)
            self.transcript.setTextCursor(cursor)
            self._scroll_chat_to_bottom()
            return
        if isinstance(event, (ToolCallStart, ToolCallUpdate, ToolCallComplete, ToolFailure)):
            tool_id = event.tool_call_id
            title = event.title or self._kilo_tool_titles.get(tool_id) or "Kilo tool"
            if tool_id:
                self._kilo_tool_titles[tool_id] = title
            if isinstance(event, ToolCallStart):
                status = "started"
                detail = event.raw_input
            elif isinstance(event, ToolCallUpdate):
                status = event.status
                detail = event.raw_output if event.raw_output is not None else event.raw_input
            elif isinstance(event, ToolCallComplete):
                status = "completed"
                detail = event.raw_output
            else:
                status = "failed"
                detail = event.message

            # Render file edits/diffs directly in chat when payload includes them.
            payload = detail if isinstance(detail, dict) else None
            if payload is None and isinstance(getattr(event, "raw_input", None), dict):
                payload = event.raw_input
            rendered = False
            if isinstance(payload, dict):
                path = str(payload.get("path") or payload.get("file") or payload.get("filePath") or "")
                old = payload.get("old_text")
                new = payload.get("new_text")
                if old is None and isinstance(payload.get("diff"), dict):
                    old = payload["diff"].get("before")
                    new = payload["diff"].get("after")
                if isinstance(old, str) and isinstance(new, str):
                    label = path or title
                    self._add_diff_card(f"{label} · {status}", old, new)
                    rendered = True
                elif isinstance(payload.get("content"), str) and path and status in {"started", "completed"}:
                    self._add_code_card(f"{path} · {status}", str(payload.get("content")))
                    rendered = True

            summary = (
                json.dumps(detail, ensure_ascii=False, default=str)[:500]
                if detail is not None
                else ""
            )
            if not rendered:
                self._add_tool_row(f"{title} · {status}", summary, ok=status not in {"failed", "error"})
            phase = "done" if status == "completed" else "fail" if status == "failed" else "run"
            self.activity.emit(phase, title, summary[:160])
            self._set_status(f"Kilo: {title}")
            return
        if isinstance(event, PlanUpdate):
            plan = "; ".join(
                str(item.get("content", ""))
                for item in event.steps
                if item.get("content")
            )
            if plan:
                self.activity.emit("run", "Kilo plan", plan[:200])
                self._append_html(
                    f"<pre style='white-space:pre-wrap;color:{self._tokens['text_muted']}'>"
                    f"[plan] {_esc(plan[:800])}</pre>"
                )
            return
        if isinstance(event, SessionUpdate):
            if event.replayed and event.update_kind == "user_message_chunk":
                content = event.data.get("content")
                text = self._content_text(content)
                if text:
                    if self._kilo_replay_agent_open:
                        self._append_html("<br><hr>")
                        self._kilo_replay_agent_open = False
                    if not self._kilo_replay_user_open:
                        self._append_html("<b>You</b><br>")
                        self._kilo_replay_user_open = True
                    cursor = self.transcript.textCursor()
                    cursor.movePosition(cursor.MoveOperation.End)
                    cursor.insertText(text)
                    self.transcript.setTextCursor(cursor)
                    self.transcript.ensureCursorVisible()
            return
        if isinstance(event, SessionStatus):
            self._set_status(f"Kilo session: {event.status}")
            return
        if isinstance(event, RuntimeErrorEvent):
            self._append_html(
                f"<pre>[Kilo ACP error] {_esc(event.error.message)}</pre>"
            )
            return
        if isinstance(event, TaskCancelled):
            self._set_status("Kilo cancellation received")

    @staticmethod
    def _content_text(content: object) -> str:
        if isinstance(content, str):
            return content
        if isinstance(content, dict):
            text = content.get("text")
            return text if isinstance(text, str) else ""
        if isinstance(content, list):
            return "".join(
                item.get("text", "")
                for item in content
                if isinstance(item, dict) and isinstance(item.get("text"), str)
            )
        return ""

    @Slot(str, str, object)
    def _on_kilo_session_ready(
        self, session_id: str, runtime_version: str, session_data: dict
    ) -> None:
        self._kilo_session_id = session_id
        self._kilo_session_cwd = self._kilo_task_cwd
        self._kilo_resume_selected = False
        storage = self.runtime.storage
        if storage is None or not self._kilo_project_id:
            return
        try:
            existing = storage.get_kilo_session(session_id)
            options = session_data.get("configOptions", [])
            selected_mode = ""
            selected_model = ""
            if isinstance(options, list):
                for option in options:
                    if not isinstance(option, dict):
                        continue
                    if option.get("id") == "mode":
                        selected_mode = str(option.get("currentValue", ""))
                    elif option.get("id") == "model":
                        selected_model = str(option.get("currentValue", ""))
            modes = session_data.get("modes")
            if not selected_mode and isinstance(modes, dict):
                selected_mode = str(modes.get("currentModeId", ""))
            storage.save_kilo_session(
                KiloSessionRecord(
                    session_id=session_id,
                    project_id=self._kilo_project_id,
                    project_root=self._kilo_task_cwd,
                    protocol_version=1,
                    runtime_version=runtime_version,
                    title=(
                        existing.title
                        if existing is not None and existing.title
                        else self._kilo_task_title[:100]
                    ),
                    created_at=existing.created_at if existing is not None else 0.0,
                    selected_mode=selected_mode or (
                        existing.selected_mode if existing is not None else ""
                    ),
                    selected_model=self._kilo_model_id() or selected_model,
                    status="active",
                )
            )
            self._refresh_kilo_session_choices(session_id)
        except (OSError, sqlite3.Error) as exc:
            self._append_html(
                f"<pre>[Kilo session storage error] {_esc(str(exc))}</pre>"
            )

    @Slot(object)
    def _on_kilo_permission(self, request: PermissionRequest) -> None:
        self.activity.emit("wait", "Kilo requests permission", request.title)
        call = request.tool_call
        detail = call.get("rawInput", call.get("content", ""))
        detail_text = json.dumps(detail, ensure_ascii=False, default=str) if detail else ""
        box = QMessageBox(QMessageBox.Icon.Warning, "Kilo permission request", request.title, parent=self)
        box.setInformativeText(
            "Kilo is asking to perform an operation. This permission is handled by Kilo; "
            "it is not a KALI sandbox or backup boundary."
            + (f"\n\n{detail_text[:1200]}" if detail_text else "")
        )
        buttons: list[tuple[object, ACPOption]] = []
        reject_button = None
        for option in request.options:
            is_allow = option.kind in {"allow_once", "allow_always"}
            button = box.addButton(
                option.name or option.kind or "Choose",
                QMessageBox.ButtonRole.AcceptRole if is_allow else QMessageBox.ButtonRole.RejectRole,
            )
            buttons.append((button, option))
            if not is_allow and reject_button is None:
                reject_button = button
        if not buttons:
            selected_option = None
        else:
            if reject_button is not None:
                box.setDefaultButton(reject_button)
            box.exec()
            clicked = box.clickedButton()
            selected_option = next(
                (option for button, option in buttons if button is clicked),
                None,
            )
        selected_id = selected_option.option_id if selected_option is not None else None
        worker = self._kilo_worker
        if worker is not None:
            try:
                worker.resolve_permission(request.request_id, selected_id)
            except RuntimeError as exc:
                self._append_html(f"<pre>[permission response error] {_esc(str(exc))}</pre>")
        self._audit_kilo_permission(request, selected_option)
        approved = selected_option is not None and selected_option.kind in {
            "allow_once",
            "allow_always",
        }
        self.activity.emit(
            "run" if approved else "fail",
            "Kilo permission answered",
            "Approved" if approved else "Denied",
        )
        self._set_status("Kilo running..." if approved else "Kilo permission denied")

    def _audit_kilo_permission(
        self, request: PermissionRequest, selected_option: ACPOption | None
    ) -> None:
        storage = self.runtime.storage
        if storage is None:
            self._append_html("<pre>[audit] No local storage is configured for this decision.</pre>")
            return
        approved = selected_option is not None and selected_option.kind in {
            "allow_once",
            "allow_always",
        }
        args = {
            "operation": request.operation,
            "tool_call_id": str(request.tool_call.get("toolCallId", "")),
        }
        result = {
            "decision": "approved" if approved else "denied",
            "option_id": selected_option.option_id if selected_option is not None else None,
        }
        try:
            storage.log_audit(self.session.id, "kilo_permission", args, result, approved)
        except (OSError, sqlite3.Error) as exc:
            self._append_html(f"<pre>[audit error] {_esc(str(exc))}</pre>")

    @Slot(object, str)
    def _on_kilo_permission_decided(
        self, request: PermissionRequest, option_id: str
    ) -> None:
        selected = next(
            (option for option in request.options if option.option_id == option_id),
            None,
        )
        self._audit_kilo_permission(request, selected)

    @Slot(int, str, str)
    def _on_kilo_done(self, code: int, session_id: str, stop_reason: str) -> None:
        self._render_kilo_prompt_without_agent()
        if session_id:
            self._kilo_session_id = session_id
            self._kilo_session_cwd = self._kilo_task_cwd
        self._kilo_resume_selected = False
        self.send_btn.setEnabled(True)
        self.cancel_btn.setEnabled(False)
        stopped = self._cancel_requested or stop_reason == "cancelled"
        state = "cancelled" if stopped else "completed" if code == 0 else "failed"
        failure_reason = (
            "Kilo ACP turn cancelled"
            if stopped
            else ""
            if state == "completed"
            else f"Kilo did not complete the turn (stop reason: {stop_reason or 'unknown'})."
        )
        self._finalize_kilo_changes(state, failure_reason)
        self._set_saved_kilo_session_status(session_id, state)
        if stopped:
            self._set_status("Stopped")
            self._finish_task("Stopped", "Kilo ACP turn cancelled")
        elif code == 0:
            self._set_status("Ready")
            self._finish_task("Completed", f"Kilo stop reason: {stop_reason}")
        else:
            self._set_status("Kilo failed")
            self._finish_task(
                "Failed",
                f"Kilo did not complete the turn (stop reason: {stop_reason or 'unknown'}).",
            )
        self.run_finished.emit()

    @Slot(str)
    def _on_kilo_failed(self, err: str) -> None:
        self._render_kilo_prompt_without_agent()
        self._set_saved_kilo_session_status(self._kilo_session_id, "failed")
        self._finalize_kilo_changes("failed", err[:200])
        self.send_btn.setEnabled(True)
        self.cancel_btn.setEnabled(False)
        self._set_status("Kilo error")
        self._append_html(f"<pre>[error] {_esc(err)}</pre>")
        self._finish_task("Failed", err[:200])
        self.run_finished.emit()

    @Slot()
    def _cleanup_kilo_worker(self) -> None:
        if self._kilo_worker is not None and not self._kilo_worker.isRunning():
            self._kilo_worker = None

    def _set_saved_kilo_session_status(self, session_id: str, status: str) -> None:
        storage = self.runtime.storage
        if storage is None or not session_id:
            return
        try:
            storage.update_kilo_session_status(session_id, status)
            self._refresh_kilo_session_choices(session_id)
        except (OSError, sqlite3.Error) as exc:
            self._append_html(
                f"<pre>[Kilo session storage error] {_esc(str(exc))}</pre>"
            )

    def _finalize_kilo_changes(
        self, task_state: str = "completed", failure_reason: str = ""
    ) -> None:
        if not self._kilo_task_id or self.runtime.workspace.root is None:
            return
        try:
            records = self._change_tracker.finalize_task(
                self._kilo_task_id,
                self.runtime.workspace.root,
                kilo_session_id=self._kilo_session_id,
                project_id=self._kilo_project_id,
            )
            storage = self.runtime.storage
            if storage is not None:
                task = storage.load_task(self._kilo_task_id)
                if task is not None:
                    now = time.time()
                    task.state = task_state
                    task.updated_at = now
                    task.completed_at = now
                    task.failure_reason = failure_reason
                    if task_state == "completed":
                        task.completion_summary = (
                            f"Detected {len(records)} changed file(s)."
                            if records
                            else "No filesystem changes detected."
                        )
                    elif task_state == "cancelled":
                        task.completion_summary = (
                            f"Cancelled after detecting {len(records)} changed file(s)."
                        )
                    else:
                        task.completion_summary = (
                            f"Failed after detecting {len(records)} changed file(s)."
                        )
                    storage.save_task(task)
            self.agent_changes_updated.emit()
            if records:
                self._append_html(
                    "<pre>[change review] "
                    f"Detected {len(records)} changed file(s). Open Changes to review.</pre>"
                )
                self.agent_files_changed.emit(records)
        except (OSError, sqlite3.Error) as exc:
            self._append_html(
                f"<pre>[change tracking error] {_esc(str(exc))}</pre>"
            )

    def _shutdown_kilo_client(self) -> None:
        discovery = self._kilo_discovery_worker
        if discovery is not None and discovery.isRunning():
            discovery.wait(22000)
        self._kilo_discovery_worker = None
        worker = self._kilo_worker
        if worker is not None and worker.isRunning():
            worker.cancel()
            if not worker.wait(10000):
                if worker.client is not None:
                    worker.client.shutdown()
                self._kilo.cancel_current()
                worker.wait()
        client = self._kilo_acp_client
        self._kilo_acp_client = None
        if client is not None:
            client.shutdown()

    def closeEvent(self, event) -> None:  # noqa: N802 (Qt API)
        self._shutdown_kilo_client()
        super().closeEvent(event)

    def send_message(self) -> None:
        text = self.input.toPlainText().strip()
        if not text or self._thread is not None or self._kilo_worker is not None:
            return
        if self.agent_combo.currentData() == "kilo":
            self._send_kilo(text)
            return
        # Soft warning for local models not validated for tool calling.
        try:
            cfg = getattr(getattr(self.runtime, "model_manager", None), "config", None)
            ai = getattr(cfg, "ai", None)
            provider = str(getattr(ai, "provider", "") or "").lower()
            model = str(getattr(ai, "model_name", "") or getattr(ai, "model_path", "") or "").strip()
            if provider in {"ollama", "ollama_v1"} and model:
                from aura.ai.model_capabilities import ModelCapabilityStore
                cap = ModelCapabilityStore().get(model, "ollama")
                if cap.tool_call_ok is False:
                    warning = f"Warning: {model} failed local tool-call validation; agent actions may be unreliable."
                    self._append_html(f"<i style='color:{self._tokens['warning']}'>{_esc(warning)}</i><br>")
                elif cap.tool_call_ok is None:
                    warning = f"Warning: {model} has no local tool-call validation result yet."
                    self._append_html(f"<i style='color:{self._tokens['warning']}'>{_esc(warning)}</i><br>")
        except Exception:
            pass
        self.input.clear()
        self.task_card.setVisible(True)
        self.result_card.setVisible(False)
        self._cancel_requested = False
        self.task_title.setText(text)
        self.task_state.setText("Running")
        self.task_state.setProperty("state", "busy")
        self.task_state.style().unpolish(self.task_state)
        self.task_state.style().polish(self.task_state)
        self._task_started = time.monotonic()
        self.task_meta.setText("0s")
        self._timer.start()
        self._add_bubble("You", text, kind="user")
        self._stream_buffer = ""
        self._active_assistant = self._add_bubble("KALI", "Thinking…", kind="assistant")

        self.send_btn.setEnabled(False)
        self.cancel_btn.setEnabled(True)
        self.approval_card.setVisible(False)
        self._pending_approval = None
        self._set_status("Starting...")
        self.activity.emit("start", "Task submitted", text[:160])

        thread = QThread(self)
        worker = AgentWorker(self.runtime, self.session.id, text)
        worker.moveToThread(thread)
        thread.started.connect(worker.run)
        worker.delta.connect(self._on_delta)
        worker.status.connect(self._on_status)
        worker.tool_call.connect(self._on_tool)
        worker.tool_result.connect(self._on_tool_result)
        worker.approval_requested.connect(self._on_approval)
        worker.finished.connect(self._on_finished)
        worker.failed.connect(self._on_failed)
        worker.finished.connect(thread.quit)
        worker.failed.connect(thread.quit)
        thread.finished.connect(worker.deleteLater)
        thread.finished.connect(thread.deleteLater)
        thread.finished.connect(self._cleanup_thread)
        self._thread = thread
        self._worker = worker
        thread.start()

    def is_running(self) -> bool:
        return self._thread is not None or self._kilo_worker is not None

    def cancel(self) -> None:
        self._cancel_requested = True
        if self._kilo_worker is not None:
            self._kilo_worker.cancel()
        else:
            self.runtime.cancel(self.session.id)
        self._set_status("Cancelling...")
        self.activity.emit("wait", "Cancel requested", "Waiting for the agent to stop")

    def load_session(self, session_id: str) -> bool:
        """Show a stored session in the transcript and continue it."""
        if self.is_running():
            return False
        session = self.runtime.restore_session(session_id)
        if session is None:
            return False
        self.session = session
        self.mode_combo.blockSignals(True)
        self.mode_combo.setCurrentText(session.mode.label)
        self.mode_combo.blockSignals(False)
        self.clear_chat()
        # clear_chat() creates a fresh session; restore the selected one.
        self.session = session
        for message in session.messages:
            if message.role == "user":
                self._add_bubble("You", message.content, kind="user")
            elif message.role == "assistant":
                if message.content:
                    self._add_bubble("KALI", message.content, kind="assistant")
                for call in message.tool_calls or []:
                    name = (call.get("function") or {}).get("name", "tool")
                    self._add_tool_row(str(name), "", ok=True)
            elif message.role == "tool":
                body = (message.content or "")[:500]
                self._add_tool_row("result", body, ok=not body.lower().startswith("error"))
        self._set_status("Ready")
        return True

    def clear_chat(self) -> None:
        if self._thread is not None or self._kilo_worker is not None:
            return
        while self.chat_layout.count() > 1:
            item = self.chat_layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()
        self.empty_state = QLabel(
            "Ask KALI to build, fix, or explain code.\nOpen a project and choose a model to start a task."
        )
        self.empty_state.setObjectName("emptyState")
        self.empty_state.setWordWrap(True)
        self.chat_layout.insertWidget(0, self.empty_state)
        self.transcript.clear()
        self._stream_buffer = ""
        self._active_assistant = None
        self.task_card.setVisible(False)
        self.result_card.setVisible(False)
        self.approval_card.setVisible(False)
        self.session = self.runtime.create_session()
        self._kilo_session_id = ""
        self._kilo_session_cwd = ""
        self._kilo_resume_selected = False
        self._kilo_replay_agent_open = False
        self._kilo_replay_user_open = False
        self.kilo_session_combo.setCurrentIndex(0)
        self._set_status("Ready")

    def _set_status(self, text: str) -> None:
        tip = self._active_model_tooltip()
        shown = text
        if text.lower() == "ready" and tip:
            shown = f"Ready · {tip}"
        self.status_label.setText(shown)
        self.status_label.setToolTip(tip)
        self.status_changed.emit(text)

    def _update_elapsed(self) -> None:
        if self._task_started is None:
            return
        self.task_meta.setText(f"{int(time.monotonic() - self._task_started)}s")

    def _finish_task(self, state: str, detail: str = "") -> None:
        self._timer.stop()
        self._cancel_requested = False
        if self._task_started is not None:
            self.task_meta.setText(f"{int(time.monotonic() - self._task_started)}s")
        self.task_state.setText(state)
        chip_state = {"Completed": "done", "Stopped": "warn"}.get(state, "fail")
        self.task_state.setProperty("state", chip_state)
        self.task_state.style().unpolish(self.task_state)
        self.task_state.style().polish(self.task_state)
        activity_state = {"Completed": "done", "Stopped": "wait", "Failed": "fail"}.get(state, "info")
        self.activity.emit(activity_state, state, detail)

    # -- worker slots --------------------------------------------------
    @Slot(str)
    def _on_delta(self, delta: str) -> None:
        self._stream_buffer += delta
        self._render_stream()

    @Slot(str)
    def _on_status(self, status: str) -> None:
        self._set_status(status)
        if status and status != "Ready":
            self.activity.emit("run", status, "")

    @Slot(str, str)
    def _on_tool(self, name: str, args: str) -> None:
        # Show real edit/write actions directly in chat.
        try:
            parsed = json.loads(args)
        except Exception:
            parsed = None
        if name == "edit_file" and isinstance(parsed, dict):
            path = str(parsed.get("path", "file"))
            old = str(parsed.get("old_text", ""))
            new = str(parsed.get("new_text", ""))
            self._add_diff_card(f"Editing {path}", old, new)
        elif name == "write_file" and isinstance(parsed, dict):
            path = str(parsed.get("path", "file"))
            content = str(parsed.get("content", ""))
            self._add_code_card(f"Writing {path}", content)
        elif name == "run_command" and isinstance(parsed, dict):
            cmd = str(parsed.get("command", ""))
            self._add_tool_row("run_command", cmd[:300], ok=True)
        else:
            self._add_tool_row(name, args[:220], ok=True)
        self.activity.emit("run", f"Tool: {name}", args[:160])

    @Slot(str, str)
    def _on_tool_result(self, name: str, result: str) -> None:
        summary = result[:280].replace("\n", " ").strip()
        is_err = summary.lower().startswith("{\"error\"") or summary.lower().startswith("error")
        self._add_tool_row(f"{name} result", summary, ok=not is_err)
        self.activity.emit("done", f"Finished: {name}", result[:160])

    def _on_approval(
        self, approval_id: str, name: str, args: str, old_text: str, new_text: str
    ) -> None:
        """Show an inline approval card; never block the UI thread with a modal."""
        self._pending_approval = approval_id
        self.approval_detail.setText(f"{name} needs approval.\n{args[:300]}")
        if old_text or new_text:
            self.approval_diff.set_diff(old_text, new_text)
        else:
            self.approval_diff.setVisible(False)
        self.approval_card.setVisible(True)
        self.activity.emit("wait", "Waiting for approval", name)
        self._set_status("Waiting for approval")

    def _resolve_approval(self, approved: bool) -> None:
        if self._pending_approval is None:
            return
        self.runtime.resolve_approval(self._pending_approval, approved)
        self._pending_approval = None
        self.approval_card.setVisible(False)
        self.activity.emit("run", "Approval answered", "Approved" if approved else "Denied")
        self._set_status("Resuming..." if approved else "Denied")

    @Slot(str)
    def _on_finished(self, _result: str) -> None:
        if self._cancel_requested:
            self._set_status("Stopped")
            self._finish_task("Stopped", "Stopped by the user")
        else:
            self._set_status("Ready")
            self._finish_task("Completed")
        self.send_btn.setEnabled(True)
        self.cancel_btn.setEnabled(False)
        self._show_changes_summary()
        self._append_html("<hr>")
        self.run_finished.emit()

    @Slot(str)
    def _on_failed(self, err: str) -> None:
        self._stream_buffer += f"\n[error] {err}\n"
        self._render_stream()
        self._set_status("Error")
        self.send_btn.setEnabled(True)
        self.cancel_btn.setEnabled(False)
        self._finish_task("Failed", err[:200])
        self._show_changes_summary()
        self.run_finished.emit()

    def _show_changes_summary(self) -> None:
        """Show file changes reported by the runtime for the last run."""
        changes = self.runtime.run_changes(self.session.id)
        if not changes:
            self.result_card.setVisible(False)
            return
        counts = {"created": 0, "modified": 0, "deleted": 0}
        for meta in changes.values():
            status = str(meta.get("status", "modified"))
            counts[status] = counts.get(status, 0) + 1
        parts = [f"{len(changes)} file{'s' if len(changes) != 1 else ''} changed"]
        for key, label in (("created", "created"), ("modified", "modified"), ("deleted", "deleted")):
            if counts[key]:
                parts.append(f"{counts[key]} {label}")
        self.result_title.setText("Task changes")
        self.result_detail.setText(" · ".join(parts))
        shown = list(changes)[:8]
        more = len(changes) - len(shown)
        self.result_files.setText("\n".join(shown) + (f"\n… {more} more" if more else ""))
        self.restore_btn.setEnabled(True)
        self.restore_btn.setText("Restore backups")
        self.result_card.setVisible(True)

    def _restore_changes(self) -> None:
        changes = self.runtime.run_changes(self.session.id)
        if not changes:
            return
        answer = QMessageBox.question(
            self,
            "Restore backups",
            f"Restore {len(changes)} file(s) to their state before this task?\n"
            "Files the task created are removed.",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if answer != QMessageBox.StandardButton.Yes:
            return
        restored, errors = self.runtime.restore_files(self.session.id)
        if errors:
            self.result_detail.setText(f"Restored {restored}. Errors: {errors[0]}")
            self._set_status("Restore failed")
        else:
            self.result_detail.setText(f"Restored {restored} file(s) from backups.")
            self.result_files.setText("")
            self.restore_btn.setEnabled(False)
            self.restore_btn.setText("Restored")
            self._set_status("Restored")
            self.activity.emit("done", "Files restored", f"{restored} file(s)")

    def _cleanup_thread(self) -> None:
        self._thread = None
        self._worker = None

    # -- transcript ----------------------------------------------------
    def _scroll_chat_to_bottom(self) -> None:
        bar = self.chat_scroll.verticalScrollBar()
        bar.setValue(bar.maximum())

    def _add_bubble(self, author: str, body: str, *, kind: str = "assistant") -> _MessageBubble:
        self.empty_state.setVisible(False)
        bubble = _MessageBubble(author, body, kind=kind, parent=self.chat_body)
        self.chat_layout.insertWidget(self.chat_layout.count() - 1, bubble)
        self.transcript.moveCursor(self.transcript.textCursor().MoveOperation.End)
        if body:
            prefix = f"{author}: " if author else ""
            self.transcript.insertPlainText(f"{prefix}{body}\n")
        QTimer.singleShot(0, self._scroll_chat_to_bottom)
        return bubble

    def _add_tool_row(self, title: str, detail: str = "", *, ok: bool = True) -> _MessageBubble:
        prefix = "✓" if ok else "•"
        body = title if not detail else f"{title}\n{detail}"
        return self._add_bubble(f"{prefix} Tool", body, kind="tool")

    def _add_diff_card(self, title: str, old_text: str, new_text: str) -> _MessageBubble:
        bubble = self._add_bubble("Edit", title, kind="assistant")
        view = DiffView()
        view.apply_theme(self._tokens)
        view.set_diff(old_text, new_text)
        view.setMaximumHeight(260)
        bubble.add_widget(view)
        return bubble

    def _add_code_card(self, title: str, text: str) -> _MessageBubble:
        bubble = self._add_bubble("Code", title, kind="assistant")
        bubble.add_widget(_CodeBlock(title, text[:12000]))
        return bubble

    def _render_stream(self) -> None:
        if self._active_assistant is None:
            self._active_assistant = self._add_bubble("KALI", self._stream_buffer or "…")
        else:
            self._active_assistant.set_text(self._stream_buffer or "…")
        # Keep plain-text compatibility for any code reading transcript.
        self.transcript.setPlainText(self._stream_buffer)
        self._scroll_chat_to_bottom()

    def _append_html(self, html: str) -> None:
        # Compatibility path for Kilo/legacy rich fragments: render as plain text bubble.
        text = re.sub(r"<br\s*/?>", "\n", html)
        text = re.sub(r"<[^>]+>", "", text)
        text = html_lib.unescape(text).strip()
        if not text:
            return
        kind = "assistant"
        author = "System"
        lower = text.lower()
        if lower.startswith("you\n"):
            kind, author, text = "user", "You", text[4:].lstrip()
        elif lower.startswith("kali\n"):
            kind, author, text = "assistant", "KALI", text[5:].lstrip()
        elif lower.startswith("kilo\n"):
            kind, author, text = "assistant", "Kilo", text[5:].lstrip()
        elif lower.startswith("[error]") or lower.startswith("[kilo acp error]"):
            kind, author = "error", "Error"
        elif lower.startswith("[") or lower.startswith("→"):
            kind, author = "tool", "Activity"
        self._add_bubble(author, text, kind=kind)
        self.transcript.append(text)


def _esc(text: str) -> str:
    return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
