"""Automation workspace panel for workflows and run history."""
from __future__ import annotations

import time
from typing import Any

from aura.automation.engine import AutomationEngine
from aura.automation.models import ActionConfig, ActionType, TriggerConfig, TriggerType, Workflow
from aura.ui.qt import (
    QCheckBox,
    QComboBox,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QSpinBox,
    QSplitter,
    Qt,
    QVBoxLayout,
    QWidget,
    Signal,
)


class AutomationPanel(QWidget):
    workflow_run_requested = Signal(object)
    run_state_changed = Signal(bool)

    def __init__(self, state: Any, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.state = state
        self.engine = AutomationEngine(state=state)
        self._current_id = ""
        self._build_ui()
        self.refresh()

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 10, 12, 10)
        layout.setSpacing(10)

        header = QHBoxLayout()
        title = QLabel("AUTOMATIONS")
        title.setObjectName("panelTitle")
        header.addWidget(title)
        header.addStretch()
        self.status_label = QLabel("Ready")
        self.status_label.setObjectName("mutedLabel")
        header.addWidget(self.status_label)
        layout.addLayout(header)

        intro = QLabel("Create local workflows for checks, indexing, checkpoints, and agent tasks.")
        intro.setObjectName("mutedLabel")
        intro.setWordWrap(True)
        layout.addWidget(intro)

        splitter = QSplitter(Qt.Orientation.Horizontal)
        layout.addWidget(splitter, 1)

        left = QWidget()
        left_layout = QVBoxLayout(left)
        left_layout.setContentsMargins(0, 0, 0, 0)
        self.workflow_list = QListWidget()
        self.workflow_list.currentItemChanged.connect(self._on_select)
        left_layout.addWidget(self.workflow_list, 1)

        buttons = QHBoxLayout()
        self.new_btn = QPushButton("New")
        self.new_btn.clicked.connect(self._new_workflow)
        self.delete_btn = QPushButton("Delete")
        self.delete_btn.clicked.connect(self._delete_workflow)
        self.run_btn = QPushButton("Run")
        self.run_btn.setProperty("primary", True)
        self.run_btn.clicked.connect(self._run_selected)
        for btn in (self.new_btn, self.delete_btn):
            btn.setProperty("secondary", True)
        buttons.addWidget(self.new_btn)
        buttons.addWidget(self.delete_btn)
        buttons.addWidget(self.run_btn)
        left_layout.addLayout(buttons)
        splitter.addWidget(left)

        right = QWidget()
        right_layout = QVBoxLayout(right)
        right_layout.setContentsMargins(0, 0, 0, 0)

        form = QFormLayout()
        self.name_edit = QLineEdit()
        self.description_edit = QLineEdit()
        self.enabled_check = QCheckBox("Enabled")
        self.trigger_combo = QComboBox()
        self.trigger_combo.addItem("Manual", TriggerType.MANUAL.value)
        self.trigger_combo.addItem("When project opens", TriggerType.PROJECT_OPENED.value)
        self.trigger_combo.addItem("On file change", TriggerType.FILE_CHANGED.value)
        self.trigger_combo.addItem("Every N minutes", TriggerType.INTERVAL.value)
        self.interval_spin = QSpinBox()
        self.interval_spin.setRange(1, 1440)
        self.interval_spin.setValue(30)
        self.interval_spin.setSuffix(" min")
        self.action_combo = QComboBox()
        self.action_combo.addItem("Run command", ActionType.RUN_COMMAND.value)
        self.action_combo.addItem("Run tests", ActionType.RUN_TESTS.value)
        self.action_combo.addItem("Run lint", ActionType.RUN_LINT.value)
        self.action_combo.addItem("Run build", ActionType.RUN_BUILD.value)
        self.action_combo.addItem("Refresh project index", ActionType.REFRESH_INDEX.value)
        self.action_combo.addItem("Create checkpoint", ActionType.CREATE_CHECKPOINT.value)
        self.action_combo.addItem("Run agent task", ActionType.RUN_AGENT_TASK.value)
        self.action_combo.addItem("Git status", ActionType.GIT_STATUS.value)
        self.action_combo.addItem("Notify", ActionType.NOTIFY.value)
        self.command_edit = QLineEdit()
        self.command_edit.setPlaceholderText("Command or prompt (depends on action)")
        form.addRow("Name", self.name_edit)
        form.addRow("Description", self.description_edit)
        form.addRow("", self.enabled_check)
        form.addRow("Trigger", self.trigger_combo)
        form.addRow("Interval", self.interval_spin)
        form.addRow("Action", self.action_combo)
        form.addRow("Command / prompt", self.command_edit)
        right_layout.addLayout(form)

        save_row = QHBoxLayout()
        save_row.addStretch()
        self.save_btn = QPushButton("Save workflow")
        self.save_btn.clicked.connect(self._save_current)
        save_row.addWidget(self.save_btn)
        right_layout.addLayout(save_row)

        history_label = QLabel("Recent runs")
        history_label.setObjectName("panelTitle")
        right_layout.addWidget(history_label)
        self.history = QPlainTextEdit()
        self.history.setReadOnly(True)
        self.history.setMaximumBlockCount(2000)
        right_layout.addWidget(self.history, 1)
        splitter.addWidget(right)
        splitter.setSizes([260, 520])

    def refresh(self) -> None:
        workflows = self.engine.list_workflows()
        selected = self._current_id
        self.workflow_list.clear()
        for workflow in workflows:
            label = workflow.name
            if not workflow.enabled:
                label += " (disabled)"
            item = QListWidgetItem(label)
            item.setData(Qt.ItemDataRole.UserRole, workflow.id)
            self.workflow_list.addItem(item)
            if workflow.id == selected:
                self.workflow_list.setCurrentItem(item)
        if self.workflow_list.currentItem() is None and self.workflow_list.count() > 0:
            self.workflow_list.setCurrentRow(0)
        self._refresh_history()

    def _refresh_history(self) -> None:
        runs = self.engine.list_runs(limit=20)
        lines = []
        for run in runs:
            stamp = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(run.started_at or time.time()))
            lines.append(f"[{stamp}] {run.workflow_name} — {run.summary or run.status.value}")
            if run.error:
                lines.append(f"  error: {run.error}")
        self.history.setPlainText("\n".join(lines) if lines else "No automation runs yet.")

    def _current_workflow(self) -> Workflow | None:
        item = self.workflow_list.currentItem()
        if item is None:
            return None
        workflow_id = str(item.data(Qt.ItemDataRole.UserRole) or "")
        for workflow in self.engine.list_workflows():
            if workflow.id == workflow_id:
                return workflow
        return None

    def _on_select(self, current: QListWidgetItem | None, _previous: QListWidgetItem | None = None) -> None:
        if current is None:
            return
        workflow_id = str(current.data(Qt.ItemDataRole.UserRole) or "")
        workflow = next((w for w in self.engine.list_workflows() if w.id == workflow_id), None)
        if workflow is None:
            return
        self._current_id = workflow.id
        self.name_edit.setText(workflow.name)
        self.description_edit.setText(workflow.description)
        self.enabled_check.setChecked(workflow.enabled)
        self._set_combo(self.trigger_combo, workflow.trigger.type.value)
        self.interval_spin.setValue(max(1, (workflow.trigger.interval_seconds or 1800) // 60))
        action = workflow.actions[0] if workflow.actions else ActionConfig()
        self._set_combo(self.action_combo, action.type.value)
        self.command_edit.setText(action.command or action.prompt or action.message)

    def _set_combo(self, combo: QComboBox, value: str) -> None:
        index = combo.findData(value)
        if index >= 0:
            combo.setCurrentIndex(index)

    def _new_workflow(self) -> None:
        root = str(self.state.workspace.root) if self.state.workspace.root else ""
        workflow = Workflow(name="New workflow", project_root=root)
        self.engine.upsert_workflow(workflow)
        self._current_id = workflow.id
        self.refresh()
        self.status_label.setText("New workflow created")

    def _delete_workflow(self) -> None:
        workflow = self._current_workflow()
        if workflow is None:
            return
        self.engine.delete_workflow(workflow.id)
        self._current_id = ""
        self.refresh()
        self.status_label.setText("Workflow deleted")

    def _save_current(self) -> None:
        workflow = self._current_workflow() or Workflow()
        workflow.name = self.name_edit.text().strip() or "Untitled workflow"
        workflow.description = self.description_edit.text().strip()
        workflow.enabled = self.enabled_check.isChecked()
        workflow.trigger = TriggerConfig(
            type=TriggerType(self.trigger_combo.currentData()),
            interval_seconds=self.interval_spin.value() * 60,
        )
        action_type = ActionType(self.action_combo.currentData())
        text = self.command_edit.text().strip()
        action = ActionConfig(type=action_type, name=self.action_combo.currentText())
        if action_type == ActionType.RUN_COMMAND:
            action.command = text
        elif action_type == ActionType.RUN_AGENT_TASK:
            action.prompt = text
        elif action_type == ActionType.NOTIFY:
            action.message = text
        else:
            action.command = text
        workflow.actions = [action]
        workflow.project_root = str(self.state.workspace.root) if self.state.workspace.root else workflow.project_root
        self.engine.upsert_workflow(workflow)
        self._current_id = workflow.id
        self.refresh()
        self.status_label.setText("Workflow saved")

    def _run_selected(self) -> None:
        workflow = self._current_workflow()
        if workflow is None:
            return
        if self.state.workspace.root is None:
            QMessageBox.warning(self, "No workspace", "Open a project before running automations.")
            return
        self.status_label.setText(f"Running: {workflow.name}")
        self.run_btn.setEnabled(False)
        self.run_state_changed.emit(True)
        self.workflow_run_requested.emit(workflow)

    def handle_run_finished(self, run: Any) -> None:
        self.run_btn.setEnabled(True)
        self.run_state_changed.emit(False)
        self.status_label.setText(run.summary if run else "Run finished")
        self._refresh_history()

    def run_due_schedules(self) -> None:
        due = self.engine.due_workflows()
        if not due or self.engine.is_running:
            return
        workflow = due[0]
        workflow = self.engine.mark_scheduled(workflow)
        self.engine.upsert_workflow(workflow)
        self.status_label.setText(f"Scheduled: {workflow.name}")
        self.run_btn.setEnabled(False)
        self.run_state_changed.emit(True)
        self.workflow_run_requested.emit(workflow)
