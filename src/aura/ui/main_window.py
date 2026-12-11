"""Main application window."""
from __future__ import annotations

import asyncio
import threading
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Any

from aura.ai.model_capabilities import ModelCapabilityStore
from aura.branding import APP_DISPLAY_NAME, APP_TAGLINE
from aura.core.config import AppConfig
from aura.core.permissions import MODE_LABELS, normalize_mode
from aura.core.state import AppState
from aura.ui.dialogs.history_dialog import HistoryDialog
from aura.ui.dialogs.model_dialog import ModelDialog
from aura.ui.qt import (
    QAction,
    QActionGroup,
    QApplication,
    QDockWidget,
    QFileDialog,
    QKeySequence,
    QLabel,
    QMainWindow,
    QMessageBox,
    QObject,
    QRunnable,
    QStackedWidget,
    Qt,
    QThread,
    QThreadPool,
    QTimer,
    QToolBar,
    QToolButton,
    Signal,
)
from aura.ui.theme.tokens import LAYOUT, PANEL, build_qss, resolve_theme, tokens_for
from aura.ui.widgets.activity_panel import ActivityPanel
from aura.ui.widgets.automation_panel import AutomationPanel
from aura.ui.widgets.changes_panel import ChangesPanel
from aura.ui.widgets.chat_panel import ChatPanel
from aura.ui.widgets.command_palette import CommandPalette, QuickOpenDialog
from aura.ui.widgets.context_sidebar import ContextSidebar
from aura.ui.widgets.editor_tabs import EditorTabs
from aura.ui.widgets.git_panel import GitPanel
from aura.ui.widgets.header_bar import HeaderBar
from aura.ui.widgets.local_models_panel import LocalModelsPanel
from aura.ui.widgets.output_panel import OutputPanel
from aura.ui.widgets.preview_panel import PreviewPanel
from aura.ui.widgets.project_explorer import ProjectExplorer
from aura.ui.widgets.search_panel import SearchPanel
from aura.ui.widgets.settings_workspace import SettingsWorkspace
from aura.ui.widgets.terminal_panel import TerminalPanel

_PROVIDER_HEALTH_TIMEOUT_SECONDS = 8.0


class _ProviderHealthSignals(QObject):
    completed = Signal(bool, str)


_ACTIVE_PROVIDER_HEALTH_SIGNALS: set[_ProviderHealthSignals] = set()
_PROVIDER_HEALTH_SIGNALS_LOCK = threading.Lock()


class _ProviderHealthWorker(QRunnable):
    def __init__(
        self, list_models: Callable[[], Awaitable[list[Any]]]
    ) -> None:
        super().__init__()
        self._list_models = list_models
        self.signals = _ProviderHealthSignals()
        self._cancelled = False
        self._signal_lock = threading.Lock()
        with _PROVIDER_HEALTH_SIGNALS_LOCK:
            _ACTIVE_PROVIDER_HEALTH_SIGNALS.add(self.signals)

    def cancel(self) -> None:
        with self._signal_lock:
            self._cancelled = True

    def run(self) -> None:
        from aura.ai.model_manager import ModelConnectionError

        try:
            models = asyncio.run(
                asyncio.wait_for(
                    self._list_models(),
                    timeout=_PROVIDER_HEALTH_TIMEOUT_SECONDS,
                )
            )
            detail = f"{len(models)} models available"
            result = (True, detail)
        except ModelConnectionError as exc:
            result = (False, str(exc))
        except TimeoutError:
            result = (
                False,
                f"Provider health check timed out after "
                f"{_PROVIDER_HEALTH_TIMEOUT_SECONDS:g} seconds",
            )
        except Exception as exc:
            result = (False, f"{type(exc).__name__}: {exc}")
        try:
            with self._signal_lock:
                if not self._cancelled:
                    self.signals.completed.emit(*result)
        finally:
            with _PROVIDER_HEALTH_SIGNALS_LOCK:
                _ACTIVE_PROVIDER_HEALTH_SIGNALS.discard(self.signals)


class _AutomationWorker(QObject):
    finished = Signal(object)
    failed = Signal(str)

    def __init__(self, engine, workflow, trigger_type=None):
        super().__init__()
        self.engine = engine
        self.workflow = workflow
        self.trigger_type = trigger_type

    def run(self):
        try:
            run = self.engine.run_workflow(self.workflow, trigger_type=self.trigger_type)
            self.finished.emit(run)
        except Exception as exc:
            self.failed.emit(f"{type(exc).__name__}: {exc}")


class MainWindow(QMainWindow):
    def __init__(self, state: AppState) -> None:
        super().__init__()
        self.state = state
        self.setWindowTitle(APP_DISPLAY_NAME)
        self.setMinimumSize(LAYOUT["min_window_width"], LAYOUT["min_window_height"])
        self._current_workspace = "agent"
        self._provider_health_worker: _ProviderHealthWorker | None = None
        self._automation_thread: QThread | None = None
        self._automation_worker: _AutomationWorker | None = None
        self._settings_dock_visibility: dict[QDockWidget, bool] | None = None
        self._settings_return_workspace = "agent"
        self.resize(state.config_service.config.window.width, state.config_service.config.window.height)
        if state.config_service.config.window.maximized:
            self.showMaximized()
        self._build_widgets()
        self._build_header()
        self._build_rail()
        self._build_docks()
        self._build_menu()
        self._connect_events()
        self._apply_window_icon()
        self._apply_theme()
        self._apply_settings()
        self._select_workspace("agent")
        self._restore_last_workspace()
        self._start_automation_scheduler()
        self._shell_sized = False
        self.statusBar().showMessage("Ready", 3000)
        # Probe provider health after the window is shown so the health chip
        # reflects the real connection state from the start.
        QTimer.singleShot(500, self._check_provider_health)

    def _apply_window_icon(self) -> None:
        icon_path = Path(__file__).resolve().parent / "assets" / "kali.svg"
        if icon_path.exists():
            try:
                from aura.ui.qt import QIcon

                self.setWindowIcon(QIcon(str(icon_path)))
            except Exception:
                pass

    def showEvent(self, event) -> None:  # noqa: N802 (Qt API)
        super().showEvent(event)
        if not self._shell_sized:
            self._shell_sized = True
            # Apply after the first layout pass so Qt keeps the dock widths.
            QTimer.singleShot(0, self._apply_shell_sizes)
            self._apply_shell_sizes()

    def _apply_shell_sizes(self) -> None:
        """Apply token widths to the visible shell docks."""
        self.resizeDocks(
            [self.context_dock, self.chat_dock],
            [PANEL["sidebar"], PANEL["agent"]],
            Qt.Orientation.Horizontal,
        )
        self.resizeDocks([self.timeline_dock], [PANEL["timeline"]], Qt.Orientation.Horizontal)

    def _build_widgets(self) -> None:
        self.editor_tabs = EditorTabs(self)
        self.settings_workspace = SettingsWorkspace(self.state.config_service.config, self)
        self.workspace_stack = QStackedWidget(self)
        self.workspace_stack.addWidget(self.editor_tabs)
        self.workspace_stack.addWidget(self.settings_workspace)
        self.setCentralWidget(self.workspace_stack)
        self.settings_workspace.settings_saved.connect(self._save_settings)
        self.settings_workspace.cancel_requested.connect(self._cancel_settings)
        self.settings_workspace.model_requested.connect(self.open_model_dialog)

        self.explorer = ProjectExplorer(self)
        self.terminal = TerminalPanel(self.state.process_supervisor, self)
        self.output_panel = OutputPanel(self)
        self.git_panel = GitPanel(self)
        self.search_panel = SearchPanel(self)
        self.chat_panel = ChatPanel(self.state.agent_runtime, self)
        self.activity_panel = ActivityPanel(self)
        self.automation_panel = AutomationPanel(self.state, self)
        self.preview_panel = PreviewPanel(self)
        self.context_sidebar = ContextSidebar(self)
        self.local_models_panel = LocalModelsPanel(self)
        cfg = self.state.config_service.config
        if cfg.ai.base_url:
            self.local_models_panel.set_base_url(cfg.ai.base_url)
        root = str(self.state.workspace.root) if self.state.workspace.root else ""
        if root:
            self.local_models_panel.set_workspace_root(root)
        self.changes_panel = ChangesPanel(
            self.state.storage,
            root,
            self,
        )
        self._build_status_bar()

    # -- header / navigation -------------------------------------------
    def _build_header(self) -> None:
        self.header = HeaderBar(self)
        toolbar = QToolBar("Header", self)
        toolbar.setObjectName("appHeaderBar")
        toolbar.setMovable(False)
        toolbar.setFloatable(False)
        toolbar.addWidget(self.header)
        self.addToolBar(Qt.ToolBarArea.TopToolBarArea, toolbar)
        self.header_toolbar = toolbar

        self.header.search_requested.connect(self.show_command_palette)
        self.header.palette_requested.connect(self.show_command_palette)
        self.header.settings_requested.connect(self.open_settings)
        self.header.theme_requested.connect(self._cycle_theme)
        self.header.model_requested.connect(self.open_model_dialog)
        self.header.provider_health_requested.connect(self._check_provider_health)
        self.header.open_folder_requested.connect(self.open_folder_dialog)
        self.header.project_selected.connect(self.open_workspace)
        self.header.sidebar_toggled.connect(self._toggle_context)
        self.header.permission_mode_changed.connect(self._set_permission_mode)
        cfg = self.state.config_service.config
        self.header.set_project(
            Path(cfg.last_workspace).name if cfg.last_workspace else "No project",
            cfg.recent_workspaces,
        )
        self.header.set_model(self._model_status_text())
        self.header.set_permission_mode(cfg.approval.mode)

    def _build_rail(self) -> None:
        rail = QToolBar("Navigation", self)
        rail.setObjectName("navRail")
        rail.setMovable(False)
        rail.setFloatable(False)
        rail.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextOnly)
        rail.setFixedWidth(PANEL["rail"])
        rail_layout = rail.layout()
        if rail_layout is not None:
            rail_layout.setContentsMargins(4, 8, 4, 8)
        self.addToolBar(Qt.ToolBarArea.LeftToolBarArea, rail)
        self.nav_rail = rail
        self._rail_buttons: dict[str, QToolButton] = {}

        def add_button(label: str, glyph: str, tip: str, key: str) -> None:
            btn = QToolButton()
            btn.setObjectName("railButton")
            btn.setText(f"{glyph}\n{label}")
            btn.setToolTip(tip)
            btn.setAccessibleName(tip)
            btn.setAccessibleDescription(label)
            size = PANEL["rail_button"]
            btn.setFixedSize(size, size + 2)
            btn.setCheckable(True)
            btn.clicked.connect(lambda _checked=False, k=key: self._select_workspace(k))
            rail.addWidget(btn)
            self._rail_buttons[key] = btn

        add_button("Agent", "◈", "Agent workspace (Ctrl+Shift+A)", "agent")
        add_button("Editor", "</>", "Editor (Ctrl+E)", "editor")
        add_button("Repo", "▣", "Repository (Ctrl+Shift+E)", "repository")
        add_button("Terminal", ">_", "Terminal (Ctrl+`)", "terminal")
        add_button("Git", "⑂", "Git changes", "git")
        add_button("Changes", "Δ", "Agent changes review", "changes")
        add_button("Preview", "◫", "Preview workspace", "preview")
        rail.addSeparator()
        add_button("Auto", "⚡", "Automations and workflows", "automation")
        rail.addSeparator()
        add_button("Models", "◉", "Local Ollama models and runtime", "models")
        rail.addSeparator()
        add_button("History", "◷", "Session history", "history")
        add_button("Settings", "⚙", "Settings", "settings")

    # -- workspace switching -------------------------------------------
    def _select_workspace(self, key: str) -> None:
        """Switch the visible workspace and refresh the contextual sidebar."""
        if key == "history":
            if self._current_workspace == "settings":
                self._leave_settings()
            self.open_history()
            for name, button in self._rail_buttons.items():
                button.setChecked(name == self._current_workspace)
            return
        if key == "settings":
            self._show_settings_workspace()
            for name, button in self._rail_buttons.items():
                button.setChecked(name == key)
            return
        if self._current_workspace == "settings":
            self._leave_settings()
        self._current_workspace = key
        self.workspace_stack.setCurrentWidget(self.editor_tabs)
        dock_for = {
            "repository": self.explorer_dock,
            "terminal": self.terminal_dock,
            "git": self.git_dock,
            "changes": self.changes_dock,
            "preview": self.preview_dock,
            "automation": self.automation_dock,
            "models": self.models_dock,
        }
        if key in dock_for:
            self._focus_dock(dock_for[key])

        if key == "editor":
            self.editor_tabs.setFocus()
        elif key == "agent":
            self._focus_dock(self.chat_dock)
        elif key == "automation":
            self.automation_panel.refresh()
        elif key == "models":
            self.local_models_panel.refresh()

        for name, button in self._rail_buttons.items():
            button.setChecked(name == key)
        self._refresh_context()

    def _show_settings_workspace(self) -> None:
        if self._current_workspace != "settings":
            self._settings_return_workspace = self._current_workspace
            docks = (
                self.context_dock,
                self.explorer_dock,
                self.search_dock,
                self.terminal_dock,
                self.output_dock,
                self.git_dock,
                self.chat_dock,
                self.timeline_dock,
                self.preview_dock,
                self.changes_dock,
                self.models_dock,
                self.automation_dock,
            )
            self._settings_dock_visibility = {dock: not dock.isHidden() for dock in docks}
        self.settings_workspace.load_config(self.state.config_service.config)
        self._current_workspace = "settings"
        self.workspace_stack.setCurrentWidget(self.settings_workspace)
        for dock in self._settings_dock_visibility or {}:
            dock.hide()

    def _leave_settings(self) -> None:
        self.workspace_stack.setCurrentWidget(self.editor_tabs)
        for dock, visible in (self._settings_dock_visibility or {}).items():
            dock.setVisible(visible)
        self._settings_dock_visibility = None
        self._current_workspace = self._settings_return_workspace

    def _set_permission_mode(self, mode: str) -> None:
        mode = normalize_mode(mode)
        self.state.config_service.config.approval.mode = mode
        self.state.config_service.save()
        self.state.agent_runtime.set_permission_mode(mode)
        self.header.set_permission_mode(mode)
        self.statusBar().showMessage(f"Permission mode: {MODE_LABELS[mode]}", 3000)

    def _cycle_theme(self) -> None:
        order = ["dark", "cyber", "light", "system"]
        current = self.state.config_service.config.theme
        nxt = order[(order.index(current) + 1) % len(order)] if current in order else "dark"
        self.set_theme(nxt)
        self.statusBar().showMessage(f"Theme: {nxt}", 2000)

    def _show_agent(self) -> None:
        self._select_workspace("agent")

    def _show_preview(self) -> None:
        self._select_workspace("preview")

    def _toggle_explorer(self) -> None:
        self._toggle_dock(self.explorer_dock)
        if self.explorer_dock.isVisible():
            self._select_workspace("repository")

    def _toggle_terminal(self) -> None:
        self._toggle_dock(self.terminal_dock)
        if self.terminal_dock.isVisible():
            self._select_workspace("terminal")

    def _toggle_git(self) -> None:
        self._toggle_dock(self.git_dock)
        if self.git_dock.isVisible():
            self._select_workspace("git")

    def _toggle_context(self) -> None:
        self.context_dock.setVisible(not self.context_dock.isVisible())

    def _context_payload(
        self, key: str
    ) -> tuple[str, list[tuple[str, str]], list[tuple[str, str]], list[str], str, str]:
        """Build sidebar content from real application state only."""
        root = self.state.workspace.root
        project = str(root) if root else "No project open"
        cfg = self.state.config_service.config

        if key == "agent":
            session = self.chat_panel.session
            task = self.chat_panel.task_title.text() if self.chat_panel.task_card.isVisible() else ""
            memory_count = 0
            if root and self.state.project_memory is not None:
                try:
                    memory_count = len(self.state.project_memory.facts(root))
                except Exception:
                    memory_count = 0
            rows = [
                ("Project", project),
                ("Mode", session.mode.label),
                ("Agent status", self.chat_panel.status_label.text() or "Ready"),
                ("Current task", task or "No task started in this session"),
                ("Project memory", f"{memory_count} facts indexed" if root else "No project"),
            ]
            actions = [
                ("New task", "agent.new"),
                ("Clear conversation", "agent.clear"),
            ]
            if root:
                actions.append(("Reindex project", "memory.refresh"))
            note = "" if root else "Open a project so the agent has a workspace."
            return ("Agent", rows, actions, [], note, "Kilo Code task workspace")

        if key == "editor":
            files = self.editor_tabs.open_paths()
            active = self.editor_tabs.current_editor()
            rows = [
                ("Project", project),
                ("Open files", str(len(files))),
                ("Active file", Path(active.path).name if active and active.path else "None"),
            ]
            note = "" if files else "No files open. Use Quick Open (Ctrl+P)."
            return ("Editor", rows, [("Open file…", "editor.open")], files, note, "Current editor")

        if key in ("repository", "git"):
            branch = "Not a Git repository"
            changes = "—"
            if root:
                from aura.integrations.git import GitAdapter

                adapter = GitAdapter(str(root))
                try:
                    if adapter.is_repo():
                        status = adapter.status()
                        branch = status.branch or "Detached HEAD"
                        changes = str(len(status.entries))
                except Exception:
                    branch = "Git status unavailable"
            rows = [("Root", project), ("Branch", branch), ("Changed files", changes)]
            actions = [("Open explorer", "repo.explorer"), ("Open Git", "repo.git")]
            return (
                "Repository" if key == "repository" else "Git",
                rows,
                actions,
                [],
                "" if root else "Open a project folder to browse files.",
                "Files, changes and branch",
            )

        if key == "terminal":
            rows = [
                ("Working directory", getattr(self.terminal, "_cwd", "—")),
                ("Shell", self.terminal._default_shell()),
            ]
            return (
                "Terminal",
                rows,
                [("Open terminal", "terminal.open")],
                [],
                "",
                "Local shell sessions",
            )

        if key == "preview":
            url = self.preview_panel.url_edit.text().strip() or "Not set"
            rows = [("Preview URL", url), ("Embedded browser", "Unavailable in this build")]
            return (
                "Preview",
                rows,
                [("Open preview panel", "preview.open")],
                [],
                "This PySide6 build has no QtWebEngine, so preview opens in your browser.",
                "Local web preview",
            )

        if key == "automation":
            runs = self.automation_panel.engine.list_runs(limit=5)
            workflows = self.automation_panel.engine.list_workflows()
            last = runs[0].summary if runs else "No runs yet"
            rows = [
                ("Workflows", str(len(workflows))),
                ("Enabled", str(len([w for w in workflows if w.enabled]))),
                ("Last run", last),
            ]
            return (
                "Automation",
                rows,
                [("Open automations", "automation.open"), ("Refresh index", "memory.refresh")],
                [],
                "Automations run local workflows. Agent-task actions use the configured Kilo/runtime settings.",
                "Workflows and schedules",
            )

        rows = [
            ("Theme", cfg.theme),
            ("Provider", cfg.ai.provider),
            ("Model", cfg.ai.model_name or cfg.ai.model_path or "none"),
        ]
        return (
            "Settings",
            rows,
            [("Open settings", "settings.open")],
            [],
            "",
            "Application configuration",
        )

    def _refresh_context(self) -> None:
        if not hasattr(self, "context_sidebar"):
            return
        title, rows, actions, files, note, subtitle = self._context_payload(
            self._current_workspace
        )
        self.context_sidebar.set_content(
            self._current_workspace,
            title,
            rows=rows,
            actions=actions,
            files=files,
            note=note,
            subtitle=subtitle,
        )

    def _on_context_action(self, action_id: str) -> None:
        if action_id == "agent.new":
            self._select_workspace("agent")
            self.chat_panel.input.setFocus()
        elif action_id == "agent.clear":
            self.chat_panel.clear_chat()
        elif action_id == "editor.open":
            self.open_file_dialog()
        elif action_id == "repo.explorer":
            self._focus_dock(self.explorer_dock)
        elif action_id == "repo.git":
            self._focus_dock(self.git_dock)
        elif action_id == "terminal.open":
            self._focus_dock(self.terminal_dock)
        elif action_id == "preview.open":
            self._focus_dock(self.preview_dock)
        elif action_id == "settings.open":
            self.open_settings()
        elif action_id == "automation.open":
            self._select_workspace("automation")
        elif action_id == "memory.refresh":
            self._reindex_project()
        self._refresh_context()

    def _start_automation_scheduler(self) -> None:
        self._automation_timer = QTimer(self)
        self._automation_timer.setInterval(30000)
        self._automation_timer.timeout.connect(self._poll_automation_schedules)
        self._automation_timer.start()

    def _poll_automation_schedules(self) -> None:
        if self._automation_thread is not None and self._automation_thread.isRunning():
            return
        self.automation_panel.run_due_schedules()

    def _run_automation_workflow(self, workflow) -> None:
        if self._automation_thread is not None and self._automation_thread.isRunning():
            self.statusBar().showMessage("An automation is already running", 3000)
            self.automation_panel.handle_run_finished(None)
            return
        self._automation_thread = QThread(self)
        self._automation_worker = _AutomationWorker(self.automation_panel.engine, workflow)
        self._automation_worker.moveToThread(self._automation_thread)
        self._automation_thread.started.connect(self._automation_worker.run)
        self._automation_worker.finished.connect(self._on_automation_finished)
        self._automation_worker.failed.connect(self._on_automation_failed)
        self._automation_worker.finished.connect(self._automation_thread.quit)
        self._automation_worker.failed.connect(self._automation_thread.quit)
        self._automation_thread.finished.connect(self._cleanup_automation_worker)
        self._automation_thread.start()
        self.output_panel.log(f"Automation started: {workflow.name}", "Automation")

    def _on_automation_finished(self, run) -> None:
        self.automation_panel.handle_run_finished(run)
        status = getattr(run, "status", None)
        name = getattr(run, "workflow_name", "workflow")
        summary = getattr(run, "summary", "finished")
        self.output_panel.log(f"Automation finished: {name} — {summary}", "Automation")
        self.statusBar().showMessage(f"Automation: {summary}", 5000)
        outcome = "done" if str(getattr(status, "value", status)) == "completed" else "fail"
        self.activity_panel.add("Automation", summary, outcome)

    def _on_automation_failed(self, message: str) -> None:
        self.automation_panel.handle_run_finished(None)
        self.output_panel.log(f"Automation failed: {message}", "Error")
        self.statusBar().showMessage("Automation failed", 5000)
        self.activity_panel.add("Automation failed", message, "fail")

    def _on_local_model_selected(self, model_name: str) -> None:
        cfg = self.state.config_service.config
        if cfg.ai.local_only and cfg.ai.provider not in ("ollama", "ollama_v1", "llamacpp", "openai_compatible"):
            QMessageBox.warning(
                self,
                "Local-only mode",
                "Local-only mode is enabled. Switch provider to Ollama before selecting a local model.",
            )
            return
        cap = ModelCapabilityStore().get(model_name, "ollama")
        if cap.tool_call_ok is False:
            answer = QMessageBox.warning(
                self,
                "Model tool-calling not validated",
                f"'{model_name}' failed the last local tool-calling validation.\n\n"
                f"Detail: {cap.tool_call_detail or 'unknown'}\n\n"
                "This model may not work reliably as a coding agent. Select it anyway?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            )
            if answer != QMessageBox.StandardButton.Yes:
                return
        elif cap.tool_call_ok is None:
            # Unvalidated is not a failure: keep the flow unblocked and surface
            # the caveat in the status bar instead of a blocking modal.
            self.statusBar().showMessage(
                f"'{model_name}' has not passed tool-calling validation yet. "
                "Run 'Validate tool calls' in Local Models.",
                6000,
            )
        previous_provider = cfg.ai.provider
        cfg.ai.provider = "ollama"
        if previous_provider not in ("ollama", "ollama_v1", "llamacpp"):
            cfg.ai.base_url = "http://127.0.0.1:11434"
        else:
            cfg.ai.base_url = cfg.ai.base_url or "http://127.0.0.1:11434"
        cfg.ai.model_name = model_name
        cfg.ai.model_path = model_name
        self.state.config_service.save()
        self._apply_settings()
        self.state.initialize()
        self.chat_panel.runtime = self.state.agent_runtime
        self.chat_panel.session = self.state.agent_runtime.create_session()
        try:
            self.chat_panel.refresh_runtime_state()
        except Exception as exc:
            self.output_panel.log(f"Could not refresh the agent runtime: {exc}", "Error")
        self.settings_workspace.load_config(self.state.config_service.config)
        self.model_label.setText(self._model_status_text())
        self.header.set_model(self._model_status_text())
        self.statusBar().showMessage(f"Local model selected: {model_name}", 5000)

    def _on_local_models_status(self, message: str) -> None:
        if message.startswith("role:"):
            _, role, model = message.split(":", 2)
            self._assign_model_role(role, model)
            return
        if message.startswith("model:"):
            return
        self.statusBar().showMessage(message, 5000)

    def _on_local_base_url_changed(self, base_url: str) -> None:
        cfg = self.state.config_service.config
        cfg.ai.base_url = base_url
        self.state.config_service.save()
        self.state.initialize()
        self.chat_panel.runtime = self.state.agent_runtime
        self.chat_panel.session = self.state.agent_runtime.create_session()
        self.chat_panel.refresh_runtime_state()
        self.settings_workspace.load_config(cfg)
        self.header.set_model(self._model_status_text())
        self.statusBar().showMessage(f"Ollama URL updated: {base_url}", 4000)
        self._check_provider_health()

    def _assign_model_role(self, role: str, model_name: str) -> None:
        cfg = self.state.config_service.config
        attr = {
            "coding_agent": "role_coding_agent",
            "fast_assistant": "role_fast_assistant",
            "code_review": "role_code_review",
            "prompt_enhancement": "role_prompt_enhancement",
            "documentation": "role_documentation",
        }.get(role)
        if not attr:
            return
        setattr(cfg.ai, attr, model_name)
        self.state.config_service.save()
        self.settings_workspace.load_config(cfg)
        self.statusBar().showMessage(f"Assigned {model_name} to {role}", 5000)

    def _cleanup_automation_worker(self) -> None:
        if self._automation_worker is not None:
            self._automation_worker.deleteLater()
            self._automation_worker = None
        if self._automation_thread is not None:
            self._automation_thread.deleteLater()
            self._automation_thread = None

    def _build_status_bar(self) -> None:
        """A permanent right-hand indicator for token spend.

        Uses ``QLabel`` widgets added via ``addPermanentWidget`` so transient
        ``showMessage`` calls (cursor position, save confirmations) never hide it.
        """
        self.project_label = QLabel("No project")
        self.project_label.setObjectName("projectIndicator")
        self.project_label.setToolTip("Current workspace")

        self.model_label = QLabel(self._model_status_text())
        self.model_label.setObjectName("modelIndicator")
        self.model_label.setToolTip("Active AI provider and model")

        self.usage_label = QLabel("0 tok")
        self.usage_label.setObjectName("usageIndicator")
        self.usage_label.setToolTip("Tokens used in this session")
        self.cost_label = QLabel("—")
        self.cost_label.setObjectName("costIndicator")
        self.cost_label.setToolTip(
            "Estimated session cost. Shows — when the model has no known price."
        )
        self.budget_label = QLabel("")
        self.budget_label.setObjectName("budgetIndicator")
        self.budget_label.setVisible(False)

        bar = self.statusBar()
        bar.addPermanentWidget(self.project_label)
        bar.addPermanentWidget(self.model_label)
        bar.addPermanentWidget(self.budget_label)
        bar.addPermanentWidget(self.usage_label)
        bar.addPermanentWidget(self.cost_label)
        self.refresh_usage_indicator()

    def _model_status_text(self) -> str:
        ai = self.state.config_service.config.ai
        model = ai.model_name or ai.model_path or "no model"
        local = " local-only" if getattr(ai, "local_only", False) else ""
        return f"{ai.provider}:{model}{local}"

    def _check_provider_health(self) -> None:
        """Check the provider off the GUI thread and update the health chip."""
        if self._provider_health_worker is not None:
            self.statusBar().showMessage("Provider health check is already running", 3000)
            return
        model_manager = self.state.model_manager
        if model_manager is None:
            self._on_provider_health_result(False, "AI model manager is unavailable")
            return

        worker = _ProviderHealthWorker(model_manager.list_models)
        self._provider_health_worker = worker
        worker.signals.completed.connect(self._on_provider_health_result)
        self.header.set_provider_health_checking()
        self.statusBar().showMessage("Checking provider connection...", 3000)
        QThreadPool.globalInstance().start(worker)

    def _on_provider_health_result(self, healthy: bool, detail: str) -> None:
        self._provider_health_worker = None
        self.header.set_provider_health(healthy, detail)
        status = "Provider connected" if healthy else "Provider unreachable"
        self.statusBar().showMessage(f"{status}: {detail}", 5000)

    def refresh_usage_indicator(self) -> None:
        """Re-read session totals from storage and update the status bar."""
        tracker = getattr(self.state, "usage_tracker", None)
        if tracker is None:
            return
        try:
            totals = tracker.session_totals()
            budget = tracker.budget_state()
        except Exception:
            return

        total_tokens = int(totals.get("total_tokens") or 0)
        if total_tokens >= 1000:
            self.usage_label.setText(f"{total_tokens / 1000:.1f}k tok")
        else:
            self.usage_label.setText(f"{total_tokens} tok")
        source = "estimated (provider gave no counts)" if totals.get("estimated_rows") else "reported by provider"
        self.usage_label.setToolTip(
            f"Input: {totals.get('input_tokens', 0):,}\n"
            f"Output: {totals.get('output_tokens', 0):,}\n"
            f"Cached: {totals.get('cached_tokens', 0):,}\n"
            f"Source: {source}"
        )

        cost = totals.get("cost")
        # Never render an unpriced session as $0.00 — that would be a lie.
        self.cost_label.setText("—" if cost is None else f"${cost:.4f}")

        if budget.get("over") and budget.get("spent") is not None:
            self.budget_label.setText(f"over ${budget['budget']:.2f}")
            self.budget_label.setProperty("state", "over")
            self.budget_label.setVisible(True)
        else:
            self.budget_label.setVisible(False)
        # Re-polish so the QSS [state="over"] selector takes effect.
        self.budget_label.style().unpolish(self.budget_label)
        self.budget_label.style().polish(self.budget_label)

    def _build_docks(self) -> None:
        self.context_dock = QDockWidget("Context", self)
        self.context_dock.setWidget(self.context_sidebar)
        self.context_dock.setObjectName("dock_context")
        self.addDockWidget(Qt.DockWidgetArea.LeftDockWidgetArea, self.context_dock)

        self.explorer_dock = QDockWidget("Explorer", self)
        self.explorer_dock.setWidget(self.explorer)
        self.explorer_dock.setObjectName("dock_explorer")
        self.addDockWidget(Qt.DockWidgetArea.LeftDockWidgetArea, self.explorer_dock)

        self.search_dock = QDockWidget("Search", self)
        self.search_dock.setWidget(self.search_panel)
        self.search_dock.setObjectName("dock_search")
        self.addDockWidget(Qt.DockWidgetArea.LeftDockWidgetArea, self.search_dock)
        self.tabifyDockWidget(self.explorer_dock, self.search_dock)
        self.explorer_dock.raise_()

        self.terminal_dock = QDockWidget("Terminal", self)
        self.terminal_dock.setWidget(self.terminal)
        self.terminal_dock.setObjectName("dock_terminal")
        self.addDockWidget(Qt.DockWidgetArea.BottomDockWidgetArea, self.terminal_dock)

        self.output_dock = QDockWidget("Output / Problems", self)
        self.output_dock.setWidget(self.output_panel)
        self.output_dock.setObjectName("dock_output")
        self.addDockWidget(Qt.DockWidgetArea.BottomDockWidgetArea, self.output_dock)

        self.git_dock = QDockWidget("Git", self)
        self.git_dock.setWidget(self.git_panel)
        self.git_dock.setObjectName("dock_git")
        self.addDockWidget(Qt.DockWidgetArea.BottomDockWidgetArea, self.git_dock)
        self.tabifyDockWidget(self.terminal_dock, self.git_dock)
        self.tabifyDockWidget(self.terminal_dock, self.output_dock)
        self.terminal_dock.raise_()

        self.chat_dock = QDockWidget("KALI Code Agent", self)
        self.chat_dock.setWidget(self.chat_panel)
        self.chat_dock.setObjectName("dock_chat")
        self.addDockWidget(Qt.DockWidgetArea.LeftDockWidgetArea, self.chat_dock)

        self.timeline_dock = QDockWidget("Live Execution Timeline", self)
        self.timeline_dock.setWidget(self.activity_panel)
        self.timeline_dock.setObjectName("dock_timeline")
        self.addDockWidget(Qt.DockWidgetArea.RightDockWidgetArea, self.timeline_dock)

        self.preview_dock = QDockWidget("Web Preview", self)
        self.preview_dock.setWidget(self.preview_panel)
        self.preview_dock.setObjectName("dock_preview")
        self.addDockWidget(Qt.DockWidgetArea.RightDockWidgetArea, self.preview_dock)

        self.changes_dock = QDockWidget("Agent Changes", self)
        self.changes_dock.setWidget(self.changes_panel)
        self.changes_dock.setObjectName("dock_changes")
        self.addDockWidget(Qt.DockWidgetArea.RightDockWidgetArea, self.changes_dock)

        self.automation_dock = QDockWidget("Automation", self)
        self.automation_dock.setWidget(self.automation_panel)
        self.automation_dock.setObjectName("dock_automation")
        self.addDockWidget(Qt.DockWidgetArea.RightDockWidgetArea, self.automation_dock)
        self.tabifyDockWidget(self.timeline_dock, self.changes_dock)
        self.tabifyDockWidget(self.timeline_dock, self.automation_dock)
        self.timeline_dock.raise_()

        self.models_dock = QDockWidget("Local Models", self)
        self.models_dock.setWidget(self.local_models_panel)
        self.models_dock.setObjectName("dock_models")
        self.addDockWidget(Qt.DockWidgetArea.RightDockWidgetArea, self.models_dock)
        self.tabifyDockWidget(self.timeline_dock, self.models_dock)
        self.splitDockWidget(self.timeline_dock, self.preview_dock, Qt.Orientation.Horizontal)

        # Agent column on the left: repository/search stack below it.
        self.splitDockWidget(self.chat_dock, self.explorer_dock, Qt.Orientation.Vertical)
        self.tabifyDockWidget(self.chat_dock, self.search_dock)

        # Shell dimensions come from the PANEL tokens, never from literals.
        # Bound the agent rail to its token width so Qt cannot absorb the editor.
        self.context_dock.setMinimumWidth(PANEL["sidebar"])
        self.chat_dock.setMinimumWidth(PANEL["agent"])
        self.chat_dock.setMaximumWidth(PANEL["agent"])
        self.timeline_dock.setMinimumWidth(PANEL["timeline"])
        self.splitDockWidget(self.context_dock, self.chat_dock, Qt.Orientation.Horizontal)
        self.resizeDocks(
            [self.context_dock, self.chat_dock],
            [PANEL["sidebar"], PANEL["agent"]],
            Qt.Orientation.Horizontal,
        )
        self.resizeDocks([self.timeline_dock], [PANEL["timeline"]], Qt.Orientation.Horizontal)
        self.resizeDocks([self.explorer_dock], [PANEL["explorer"]], Qt.Orientation.Vertical)
        self.resizeDocks([self.preview_dock], [PANEL["preview"]], Qt.Orientation.Horizontal)
        self.resizeDocks([self.terminal_dock], [PANEL["statusbar"] * 7], Qt.Orientation.Vertical)

        # Agent-first default: repository, terminal, git and output stay hidden
        # until they are needed. Toggle them from View or with shortcuts.
        for dock in (
            self.explorer_dock,
            self.search_dock,
            self.terminal_dock,
            self.output_dock,
            self.git_dock,
            self.preview_dock,
            self.changes_dock,
            self.automation_dock,
            self.models_dock,
        ):
            dock.setVisible(False)

    def _build_menu(self) -> None:
        menubar = self.menuBar()

        file_menu = menubar.addMenu("&File")
        new_action = QAction("New File", self)
        new_action.setShortcut(QKeySequence.StandardKey.New)
        new_action.triggered.connect(self.editor_tabs.new_untitled)
        file_menu.addAction(new_action)

        open_file_action = QAction("Open File...", self)
        open_file_action.setShortcut(QKeySequence.StandardKey.Open)
        open_file_action.triggered.connect(self.open_file_dialog)
        file_menu.addAction(open_file_action)

        open_folder_action = QAction("Open Folder...", self)
        open_folder_action.triggered.connect(self.open_folder_dialog)
        file_menu.addAction(open_folder_action)

        save_action = QAction("Save", self)
        save_action.setShortcut(QKeySequence.StandardKey.Save)
        save_action.triggered.connect(lambda: self.editor_tabs.save_editor())
        file_menu.addAction(save_action)

        save_all_action = QAction("Save All", self)
        save_all_action.setShortcut(QKeySequence("Ctrl+Shift+S"))
        save_all_action.triggered.connect(self.editor_tabs.save_all)
        file_menu.addAction(save_all_action)

        file_menu.addSeparator()
        exit_action = QAction("Exit", self)
        exit_action.setShortcut(QKeySequence.StandardKey.Quit)
        exit_action.triggered.connect(self.close)
        file_menu.addAction(exit_action)

        edit_menu = menubar.addMenu("&Edit")
        find_action = QAction("Find / Replace", self)
        find_action.setShortcut(QKeySequence("Ctrl+F"))
        find_action.triggered.connect(self._toggle_find)
        edit_menu.addAction(find_action)

        view_menu = menubar.addMenu("&View")

        agent_action = QAction("Agent Workspace", self)
        agent_action.setShortcut(QKeySequence("Ctrl+Shift+A"))
        agent_action.triggered.connect(lambda: self._select_workspace("agent"))
        view_menu.addAction(agent_action)

        editor_action = QAction("Editor", self)
        editor_action.setShortcut(QKeySequence("Ctrl+E"))
        editor_action.triggered.connect(lambda: self._select_workspace("editor"))
        view_menu.addAction(editor_action)

        repo_action = QAction("Repository", self)
        repo_action.setShortcut(QKeySequence("Ctrl+Shift+E"))
        repo_action.triggered.connect(lambda: self._select_workspace("repository"))
        view_menu.addAction(repo_action)

        context_action = QAction("Context Sidebar", self)
        context_action.setShortcut(QKeySequence("Ctrl+B"))
        context_action.setCheckable(True)
        context_action.setChecked(True)
        context_action.triggered.connect(self._toggle_context)
        self.context_dock.toggleViewAction().changed.connect(
            lambda: context_action.setChecked(self.context_dock.isVisible())
        )
        view_menu.addAction(context_action)

        terminal_action = QAction("Terminal", self)
        terminal_action.setShortcut(QKeySequence("Ctrl+`"))
        terminal_action.triggered.connect(lambda: self._toggle_dock(self.terminal_dock))
        view_menu.addAction(terminal_action)
        view_menu.addSeparator()
        view_menu.addAction(self.explorer_dock.toggleViewAction())
        view_menu.addAction(self.search_dock.toggleViewAction())
        view_menu.addAction(self.output_dock.toggleViewAction())
        view_menu.addAction(self.git_dock.toggleViewAction())
        view_menu.addAction(self.chat_dock.toggleViewAction())
        view_menu.addAction(self.models_dock.toggleViewAction())
        view_menu.addSeparator()

        theme_menu = view_menu.addMenu("Theme")
        self.theme_group = QActionGroup(self)
        self.theme_group.setExclusive(True)
        current_theme = self.state.config_service.config.theme
        for key, label in (("dark", "Dark"), ("cyber", "Cyber"), ("light", "Light"), ("system", "System")):
            action = QAction(label, self, checkable=True)
            action.setChecked(current_theme == key)
            action.triggered.connect(lambda _checked, k=key: self.set_theme(k))
            self.theme_group.addAction(action)
            theme_menu.addAction(action)

        tools_menu = menubar.addMenu("&Tools")
        command_palette_action = QAction("Command Palette...", self)
        command_palette_action.setShortcut(QKeySequence("Ctrl+Shift+P"))
        command_palette_action.triggered.connect(self.show_command_palette)
        tools_menu.addAction(command_palette_action)

        quick_open_action = QAction("Quick Open File...", self)
        quick_open_action.setShortcut(QKeySequence("Ctrl+P"))
        quick_open_action.triggered.connect(self.show_quick_open)
        tools_menu.addAction(quick_open_action)
        model_action = QAction("AI Model...", self)
        model_action.setShortcut(QKeySequence("Ctrl+Shift+M"))
        model_action.triggered.connect(self.open_model_dialog)
        tools_menu.addAction(model_action)
        history_action = QAction("Session History...", self)
        history_action.triggered.connect(self.open_history)
        tools_menu.addAction(history_action)
        settings_action = QAction("Settings...", self)
        settings_action.triggered.connect(self.open_settings)
        tools_menu.addAction(settings_action)

        help_menu = menubar.addMenu("&Help")
        about_action = QAction(f"About {APP_DISPLAY_NAME}", self)
        about_action.triggered.connect(self.show_about)
        help_menu.addAction(about_action)

    def _connect_events(self) -> None:
        self.explorer.file_open_requested.connect(self.editor_tabs.open_file)
        self.explorer.file_renamed.connect(self._on_file_renamed)
        self.explorer.file_deleted.connect(self.editor_tabs.handle_external_delete)
        self.search_panel.file_open_requested.connect(self._open_file_at_line)
        self.editor_tabs.cursor_position_changed.connect(self._update_cursor_status)
        self.editor_tabs.file_saved.connect(lambda p: self.statusBar().showMessage(f"Saved: {p}", 3000))
        self.state.events.output_message.connect(self.output_panel.log)
        self.state.events.status_message.connect(self.statusBar().showMessage)
        self.chat_panel.run_finished.connect(self.refresh_usage_indicator)
        self.chat_panel.run_finished.connect(self.git_panel.refresh)
        self.chat_panel.run_finished.connect(self._refresh_open_editors)
        self.chat_panel.activity.connect(self._on_agent_activity)
        self.chat_panel.status_changed.connect(self.header.set_agent_status)
        self.chat_panel.status_changed.connect(lambda _text: self._refresh_context())
        self.chat_panel.run_finished.connect(self._refresh_context)
        self.chat_panel.agent_changes_updated.connect(self.changes_panel.refresh)
        self.chat_panel.agent_changes_updated.connect(self._show_changes_dock)
        self.chat_panel.agent_files_changed.connect(self._refresh_agent_files)
        self.changes_panel.file_open_requested.connect(self.editor_tabs.open_file)
        self.preview_panel.file_open_requested.connect(self.editor_tabs.open_file)
        self.automation_panel.workflow_run_requested.connect(self._run_automation_workflow)
        self.local_models_panel.status_changed.connect(self._on_local_models_status)
        self.local_models_panel.model_selected.connect(self._on_local_model_selected)
        self.local_models_panel.base_url_changed.connect(self._on_local_base_url_changed)
        self.local_models_panel.models_discovered.connect(self.chat_panel.set_runtime_models)
        self.editor_tabs.current_file_changed.connect(lambda _path: self._refresh_context())
        self.editor_tabs.ai_action_requested.connect(self._on_editor_ai_action)
        self.chat_panel.code_insert_requested.connect(self._insert_code_into_editor)
        self.chat_panel.context_requested.connect(self._attach_workspace_context)
        self.chat_panel.model_selected.connect(self._on_local_model_selected)
        self.context_sidebar.action_requested.connect(self._on_context_action)
        self.context_sidebar.file_activated.connect(self.editor_tabs.open_file)

    def _insert_code_into_editor(self, code: str) -> None:
        editor = self.editor_tabs.current_editor() or self.editor_tabs.new_untitled()
        editor.editor.insertPlainText(code)
        self.workspace_stack.setCurrentWidget(self.editor_tabs)
        editor.editor.setFocus()
        self.statusBar().showMessage("Inserted code block into editor", 3000)

    def _attach_workspace_context(self, kind: str) -> None:
        if kind == "active_file":
            editor = self.editor_tabs.current_editor()
            if editor is None:
                self.statusBar().showMessage("No active file open in editor", 3000)
                return
            name = Path(editor.path).name if editor.path else "Untitled"
            text = editor.text()
            if not text.strip():
                self.statusBar().showMessage("Active file is empty", 3000)
                return
            self.chat_panel.attach_context(f"File: {name}", text[:24000])
            self.statusBar().showMessage(f"Attached {name} to chat", 3000)
            return

        if kind == "selection":
            editor = self.editor_tabs.current_editor()
            if editor is None or not editor.editor.textCursor().hasSelection():
                self.statusBar().showMessage("Select code in the editor first", 3000)
                return
            name = Path(editor.path).name if editor.path else "Untitled"
            sel = editor.editor.textCursor().selectedText().replace("\u2029", "\n")
            self.chat_panel.attach_context(f"Selection: {name}", sel[:16000])
            self.statusBar().showMessage(f"Attached selection from {name}", 3000)
            return

        if kind == "git_diff":
            root = self.state.workspace.root
            if root is None:
                self.statusBar().showMessage("Open a workspace first", 3000)
                return
            from aura.integrations.git import GitAdapter

            adapter = GitAdapter(str(root))
            try:
                if not adapter.is_repo():
                    self.statusBar().showMessage("Current workspace is not a Git repository", 3000)
                    return
                diff = adapter.diff()
            except Exception as exc:
                self.statusBar().showMessage(f"Git diff failed: {exc}", 4000)
                return
            if not diff.strip():
                self.statusBar().showMessage("Working tree has no unstaged diff", 3000)
                return
            self.chat_panel.attach_context("Git Diff", diff[:24000])
            self.statusBar().showMessage("Attached Git diff to chat", 3000)
            return

        if kind == "workspace":
            root = self.state.workspace.root
            if root is None:
                self.statusBar().showMessage("Open a workspace first", 3000)
                return
            try:
                entries = sorted(p.name + ("/" if p.is_dir() else "") for p in root.iterdir())[:60]
            except OSError:
                entries = []
            open_tabs = [Path(p).name for p in self.editor_tabs.open_paths()]
            summary = (
                f"Workspace root: {root}\n"
                f"Open tabs: {', '.join(open_tabs) or 'none'}\n"
                f"Top-level entries: {', '.join(entries) or 'none'}"
            )
            self.chat_panel.attach_context(f"Workspace: {root.name}", summary)
            self.statusBar().showMessage("Attached workspace overview to chat", 3000)
            return

        if kind == "kilo_rules":
            from aura.integrations.kilo_config import discover_rules, read_rule_file

            rules = discover_rules(self.state.workspace.root)
            if not rules:
                self.statusBar().showMessage("No Kilo rules or AGENTS.md files found", 3000)
                return
            parts: list[str] = []
            for r in rules[:6]:
                text = read_rule_file(Path(r["path"])).strip()
                if text:
                    parts.append(f"### [{r['scope']}] {r['name']}\n{text[:4000]}")
            if not parts:
                self.statusBar().showMessage("Kilo rule files are empty", 3000)
                return
            self.chat_panel.attach_context("Kilo Rules", "\n\n".join(parts)[:20000])
            self.statusBar().showMessage(f"Attached {len(parts)} rule file(s) to chat", 3000)

    def _on_editor_ai_action(self, action: str, file_path: str, code: str) -> None:
        self._select_workspace("agent")
        label = Path(file_path).name if file_path else "Selection"
        self.chat_panel.attach_context(f"{label} ({action})", code[:16000])
        prompts = {
            "explain": f"Explain how `{label}` works, including key control flow, inputs, and side effects.",
            "review": f"Review `{label}` for bugs, edge cases, security issues, and maintainability improvements.",
            "refactor": f"Propose a clean, safer refactor for `{label}` without changing its public behavior.",
            "docs": f"Generate clear docstrings and inline documentation for `{label}`.",
        }
        prompt = prompts.get(action, f"Analyze `{label}`:")
        self.chat_panel.set_prefilled_prompt(prompt, auto_send=False)
        self.chat_panel.input.setFocus()

    def _trigger_editor_action(self, action: str) -> None:
        editor = self.editor_tabs.current_editor()
        if editor is None:
            self.statusBar().showMessage("Open a file in the editor first", 3000)
            return
        code = editor.selected_or_all_text()
        if not code.strip():
            self.statusBar().showMessage("Current file is empty", 3000)
            return
        self._on_editor_ai_action(action, str(editor.path or ""), code)

    def _on_agent_activity(self, phase: str, title: str, detail: str) -> None:
        if phase == "start":
            self.activity_panel.start_task(title)
        else:
            self.activity_panel.add(title, detail, phase)
        self.header.set_agent_status(self.chat_panel.status_label.text())

    def _refresh_open_editors(self) -> None:
        """Reload clean tabs after an agent may have changed files externally."""
        for path in self.editor_tabs.open_paths():
            self.editor_tabs.handle_external_change(path)

    def _show_changes_dock(self) -> None:
        self.changes_dock.setVisible(True)
        self.changes_dock.raise_()

    def _refresh_agent_files(self, records: object) -> None:
        if not isinstance(records, list):
            return
        root = self.state.workspace.root
        if root is None:
            return
        for record in records:
            path = str(root / record.file_path)
            if record.change_type == "deleted":
                self.editor_tabs.handle_external_delete(path)
            else:
                self.editor_tabs.handle_external_change(path)

    # -- layout helpers ------------------------------------------------
    def _focus_dock(self, dock: QDockWidget) -> None:
        dock.setVisible(True)
        dock.raise_()
        dock.widget().setFocus()

    def _toggle_dock(self, dock: QDockWidget) -> None:
        if dock.isVisible():
            dock.setVisible(False)
        else:
            self._focus_dock(dock)

    def set_theme(self, theme: str) -> None:
        """Persist and apply a theme preference (dark, light, cyber, system)."""
        self.state.config_service.config.theme = theme
        self.state.config_service.save()
        labels = {"Dark": "dark", "Light": "light", "Cyber": "cyber", "System": "system"}
        for action in self.theme_group.actions():
            action.setChecked(labels.get(action.text()) == theme)
        self._apply_theme()
        self.header.set_theme(theme)

    def _apply_theme(self) -> None:
        raw_theme = self.state.config_service.config.theme
        name = resolve_theme(raw_theme)
        app = QApplication.instance()
        if app is not None:
            app.setStyleSheet(build_qss(name))
        tokens = tokens_for(name)
        self.header.set_theme(raw_theme)
        self.editor_tabs.set_theme(tokens)
        self.terminal.apply_theme(tokens)
        self.chat_panel.apply_theme(tokens)
        self.git_panel.apply_theme(tokens)
        self.activity_panel.apply_theme(tokens)
        if hasattr(self.preview_panel, "apply_theme"):
            self.preview_panel.apply_theme(tokens)
        if hasattr(self.changes_panel, "apply_theme"):
            self.changes_panel.apply_theme(tokens)

    def _toggle_find(self) -> None:
        editor = self.editor_tabs.current_editor()
        if editor is not None:
            editor.toggle_find()

    def _on_file_renamed(self, old_path: str, new_path: str) -> None:
        editor = self.editor_tabs.editor_for_path(old_path)
        if editor is not None:
            editor.path = new_path
            index = self.editor_tabs.indexOf(editor)
            self.editor_tabs.setTabText(index, Path(new_path).name)
            self.editor_tabs.setTabToolTip(index, new_path)

    def _restore_last_workspace(self) -> None:
        last = self.state.config_service.config.last_workspace
        if last and Path(last).exists():
            self.open_workspace(last)

    def open_folder_dialog(self) -> None:
        path = QFileDialog.getExistingDirectory(self, "Open Workspace", str(Path.home()))
        if path:
            self.open_workspace(path)

    def open_workspace(self, path: str) -> None:
        try:
            root = self.state.workspace.open(path)
        except Exception as exc:
            QMessageBox.critical(self, "Workspace Error", str(exc))
            return
        self.explorer.set_root(str(root))
        self.search_panel.set_root(str(root))
        self.terminal.set_cwd(str(root))
        self.git_panel.set_cwd(str(root))
        self.changes_panel.set_project_root(str(root))
        try:
            modified_paths: set[str] = set()
            from aura.integrations.git import GitAdapter

            git = GitAdapter(str(root))
            if git.is_repo():
                modified_paths = {e.path for e in git.status().entries}
            self.preview_panel.set_workspace(
                str(root),
                git_modified_paths=modified_paths,
                model_text=self._model_status_text(),
            )
        except Exception:
            pass
        try:
            self.local_models_panel.set_workspace_root(str(root))
            self.local_models_panel.refresh()
        except Exception:
            pass
        self.state.config_service.add_recent_workspace(str(root))
        self.setWindowTitle(f"{APP_DISPLAY_NAME} — {root.name}")
        self.project_label.setText(root.name)
        self.project_label.setToolTip(str(root))
        self.header.set_project(root.name, self.state.config_service.config.recent_workspaces)
        self.output_panel.log(f"Opened workspace: {root}", "Output")
        self.statusBar().showMessage(f"Workspace: {root}", 5000)
        self._reindex_project(quiet=True)
        self._refresh_context()

    def _reindex_project(self, quiet: bool = False) -> int:
        """Scan the open project into local memory."""
        try:
            count = self.state.refresh_project_memory()
        except Exception as exc:
            self.output_panel.log(f"Project memory scan failed: {exc}", "Error")
            if not quiet:
                self.statusBar().showMessage("Project memory scan failed", 4000)
            return 0
        self.output_panel.log(f"Project memory: {count} facts indexed", "Output")
        if (
            self.state.agent_runtime is not None
            and not self.chat_panel.is_running()
        ):
            self.state.agent_runtime.refresh_system(self.chat_panel.session)
        if not quiet:
            self.statusBar().showMessage(f"Project memory: {count} facts indexed", 4000)
        return count

    def open_history(self) -> None:
        root = self.state.workspace.root
        if root is None:
            self.statusBar().showMessage("Open a project to see session history", 3000)
            return
        dialog = HistoryDialog(self.state.storage, str(root), self)
        if not dialog.exec() or not dialog.chosen_id:
            return
        if self.chat_panel.load_session(dialog.chosen_id):
            self._select_workspace("agent")
            self.statusBar().showMessage("Session restored", 3000)
            self._refresh_context()
        else:
            self.statusBar().showMessage("Could not open session", 4000)

    def open_file_dialog(self) -> None:
        start = str(self.state.workspace.root or Path.home())
        path, _ = QFileDialog.getOpenFileName(self, "Open File", start)
        if path:
            self.editor_tabs.open_file(path)

    def _open_file_at_line(self, path: str, line: int) -> None:
        editor = self.editor_tabs.open_file(path)
        editor.goto_line(line)

    def _update_cursor_status(self, line: int, col: int) -> None:
        self.statusBar().showMessage(f"Ln {line}, Col {col}")

    def show_command_palette(self) -> None:
        palette = CommandPalette(self)
        root = self.state.workspace.root
        palette.add_command("new_file", "File: New File", self.editor_tabs.new_untitled)
        palette.add_command("open_file", "File: Open File", self.open_file_dialog)
        palette.add_command("open_folder", "File: Open Folder", self.open_folder_dialog)
        palette.add_command("save", "File: Save", lambda: self.editor_tabs.save_editor())
        palette.add_command("save_all", "File: Save All", self.editor_tabs.save_all)
        palette.add_command("toggle_find", "Edit: Find / Replace", self._toggle_find)
        palette.add_command("show_explorer", "View: Explorer", self.explorer_dock.raise_)
        palette.add_command("show_search", "View: Search", self.search_dock.raise_)
        palette.add_command("show_terminal", "View: Terminal", self.terminal_dock.raise_)
        palette.add_command("show_git", "View: Git", self.git_dock.raise_)
        palette.add_command("show_output", "View: Output", self.output_dock.raise_)
        palette.add_command("show_chat", "View: KALI Agent", self.chat_dock.raise_)
        palette.add_command("show_models", "View: Local Models", lambda: self._select_workspace("models"))
        palette.add_command("show_automation", "View: Automations", lambda: self._select_workspace("automation"))
        palette.add_command("ai_model", "Tools: AI Model", self.open_model_dialog)
        palette.add_command("settings", "Tools: Settings", self.open_settings)
        palette.add_command("quick_open", "Go: Quick Open", self.show_quick_open)
        palette.add_command("agent_review_file", "Agent: Review Active File", lambda: self._trigger_editor_action("review"))
        palette.add_command("agent_explain_sel", "Agent: Explain Selection or File", lambda: self._trigger_editor_action("explain"))
        palette.add_command("agent_docs_file", "Agent: Generate Docstrings", lambda: self._trigger_editor_action("docs"))
        palette.add_command("kilo_fork", "Kilo: Fork Active Session", self.chat_panel.fork_kilo_session)
        palette.add_command("kilo_close", "Kilo: Close Active Session", self.chat_panel.close_kilo_session)
        if root:
            palette.add_command("refresh_git", "Git: Refresh", self.git_panel.refresh)
        palette.exec()

    def show_quick_open(self) -> None:
        root = self.state.workspace.root
        if not root:
            self.statusBar().showMessage("Open a workspace first", 3000)
            return
        dlg = QuickOpenDialog(str(root), self)
        dlg.file_selected = lambda p: self.editor_tabs.open_file(p)
        dlg.exec()

    def open_model_dialog(self) -> None:
        dlg = ModelDialog(
            self.state.config_service.config,
            self,
            project_root=self.state.workspace.root,
        )
        if dlg.exec():
            dlg.apply_to(self.state.config_service.config)
            self.state.config_service.save()
            self._apply_settings()
            self.model_label.setText(self._model_status_text())
            self.statusBar().showMessage(f"Model: {self.state.config_service.config.ai.model_name}", 3000)
            # Recreate agent runtime so it picks up new model settings
            self.state.initialize()
            self.chat_panel.runtime = self.state.agent_runtime
            self.chat_panel.session = self.state.agent_runtime.create_session()
            self.settings_workspace.load_config(self.state.config_service.config)

    def open_settings(self) -> None:
        self._select_workspace("settings")

    def _apply_settings(self) -> None:
        cfg = self.state.config_service.config
        self.editor_tabs.set_preferences(
            cfg.editor.font_family,
            cfg.editor.font_size,
            cfg.editor.tab_width,
            cfg.editor.word_wrap,
        )
        self.terminal.set_preferences(
            cfg.terminal.shell,
            cfg.terminal.font_family,
            cfg.terminal.font_size,
        )
        if self.state.agent_runtime is not None:
            self.state.agent_runtime.set_permission_mode(cfg.approval.mode)
        if self.state.usage_tracker is not None:
            self.state.usage_tracker.budget_usd = cfg.ai.session_budget_usd
        self.header.set_permission_mode(cfg.approval.mode)
        self.model_label.setText(self._model_status_text())
        theme_labels = {"dark": "Dark", "cyber": "Cyber", "light": "Light", "system": "System"}
        for action in self.theme_group.actions():
            action.setChecked(action.text() == theme_labels.get(cfg.theme))

    def _save_settings(self, config: AppConfig) -> None:
        current = self.state.config_service.config
        current.theme = config.theme
        current.editor = config.editor
        current.terminal = config.terminal
        current.ai.temperature = config.ai.temperature
        current.ai.session_budget_usd = config.ai.session_budget_usd
        current.ai.local_only = config.ai.local_only
        current.ai.role_coding_agent = config.ai.role_coding_agent
        current.ai.role_fast_assistant = config.ai.role_fast_assistant
        current.ai.role_code_review = config.ai.role_code_review
        current.ai.role_prompt_enhancement = config.ai.role_prompt_enhancement
        current.ai.role_documentation = config.ai.role_documentation
        current.approval.mode = config.approval.mode
        self.state.config_service.save()
        self._apply_settings()
        self._apply_theme()
        self.refresh_usage_indicator()
        try:
            self.chat_panel.refresh_runtime_state()
        except Exception as exc:
            self.output_panel.log(f"Could not refresh the agent runtime: {exc}", "Error")
        self.model_label.setText(self._model_status_text())
        self.header.set_model(self._model_status_text())
        self.settings_workspace.load_config(current)
        self.statusBar().showMessage("Settings saved", 3000)

    def _cancel_settings(self) -> None:
        self._select_workspace(self._settings_return_workspace)

    def show_about(self) -> None:
        QMessageBox.about(
            self,
            f"About {APP_DISPLAY_NAME}",
            f"{APP_DISPLAY_NAME}\n\n{APP_TAGLINE}\n"
            "A local-first autonomous AI development environment.\n"
            "Editor, agent, terminal, git, multi-model.",
        )

    def closeEvent(self, event) -> None:  # noqa: N802
        cfg = self.state.config_service.config
        cfg.window.width = self.width()
        cfg.window.height = self.height()
        cfg.window.maximized = self.isMaximized()
        self.state.config_service.save()
        if not self.editor_tabs.close_all():
            event.ignore()
            return
        if self._provider_health_worker is not None:
            self._provider_health_worker.cancel()
        super().closeEvent(event)
