"""Agent change review panel."""
from __future__ import annotations

from pathlib import Path

from aura.core.change_tracker import AgentChangeTracker
from aura.storage.db import AgentChangeRecord, Storage
from aura.ui.qt import (
    QAbstractItemView,
    QComboBox,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPushButton,
    QSplitter,
    QTextEdit,
    Qt,
    QVBoxLayout,
    QWidget,
    Signal,
)
from aura.ui.widgets.diff_view import diff_lines


class ChangesPanel(QWidget):
    file_open_requested = Signal(str)
    changes_changed = Signal()

    def __init__(
        self,
        storage: Storage,
        project_root: str = "",
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.storage = storage
        self.project_root = project_root
        self.tracker = AgentChangeTracker(storage)
        self._records: list[AgentChangeRecord] = []
        self._build_ui()
        self.refresh()

    def set_project_root(self, project_root: str) -> None:
        self.project_root = project_root
        self.refresh()

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(6, 6, 6, 6)

        toolbar = QHBoxLayout()
        self.task_combo = QComboBox()
        self.task_combo.setMinimumWidth(180)
        toolbar.addWidget(self.task_combo, 1)
        self.accept_all_btn = QPushButton("Accept All")
        self.reject_all_btn = QPushButton("Reject All")
        self.accept_all_btn.clicked.connect(self.accept_all)
        self.reject_all_btn.clicked.connect(self.reject_all)
        toolbar.addWidget(self.accept_all_btn)
        toolbar.addWidget(self.reject_all_btn)
        layout.addLayout(toolbar)

        splitter = QSplitter(Qt.Orientation.Vertical)
        self.change_list = QListWidget()
        self.change_list.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.change_list.currentItemChanged.connect(self._on_selection_changed)
        splitter.addWidget(self.change_list)

        bottom = QWidget()
        bottom_layout = QVBoxLayout(bottom)
        bottom_layout.setContentsMargins(0, 0, 0, 0)
        self.summary = QLabel("")
        self.summary.setWordWrap(True)
        bottom_layout.addWidget(self.summary)
        self.diff = QTextEdit()
        self.diff.setReadOnly(True)
        bottom_layout.addWidget(self.diff, 1)

        actions = QHBoxLayout()
        self.open_btn = QPushButton("Open")
        self.accept_btn = QPushButton("Accept")
        self.reject_btn = QPushButton("Reject")
        self.open_btn.clicked.connect(self.open_selected)
        self.accept_btn.clicked.connect(self.accept_selected)
        self.reject_btn.clicked.connect(self.reject_selected)
        actions.addWidget(self.open_btn)
        actions.addWidget(self.accept_btn)
        actions.addWidget(self.reject_btn)
        bottom_layout.addLayout(actions)
        splitter.addWidget(bottom)
        splitter.setSizes([180, 300])
        layout.addWidget(splitter, 1)

    def refresh(self) -> None:
        self.task_combo.blockSignals(True)
        self.task_combo.clear()
        tasks = self.storage.list_tasks()
        if not tasks:
            self.task_combo.addItem("No agent tasks", "")
        else:
            for task in tasks:
                self.task_combo.addItem(
                    f"{task.title[:48] or task.id} · {task.state}",
                    task.id,
                )
        self.task_combo.blockSignals(False)
        self.task_combo.currentIndexChanged.connect(self._refresh_task_changes)
        self._refresh_task_changes()

    def _refresh_task_changes(self) -> None:
        task_id = str(self.task_combo.currentData() or "")
        self._records = self.tracker.list_changes(task_id=task_id) if task_id else []
        self.change_list.clear()
        for record in self._records:
            marker = {
                "pending": "●",
                "accepted": "✓",
                "rejected": "↩",
                "conflicted": "!",
            }.get(record.status, "?")
            item = QListWidgetItem(f"{marker} {record.change_type}  {record.file_path}")
            item.setData(Qt.ItemDataRole.UserRole, record)
            self.change_list.addItem(item)
        if self.change_list.count():
            self.change_list.setCurrentRow(0)
        else:
            self.summary.setText("No changed files detected for this task.")
            self.diff.clear()
        self.accept_all_btn.setEnabled(bool(task_id))
        self.reject_all_btn.setEnabled(bool(task_id))

    def _selected_record(self) -> AgentChangeRecord | None:
        item = self.change_list.currentItem()
        return item.data(Qt.ItemDataRole.UserRole) if item is not None else None

    def _on_selection_changed(self, current: QListWidgetItem | None, _previous: QListWidgetItem | None) -> None:
        record = current.data(Qt.ItemDataRole.UserRole) if current is not None else None
        if not isinstance(record, AgentChangeRecord):
            self.summary.setText("")
            self.diff.clear()
            return
        old = record.original_content or ""
        new = record.new_content or ""
        if record.change_type == "deleted":
            new = ""
        elif record.change_type == "created":
            old = ""
        additions = deletions = 0
        for kind, _text in diff_lines(old, new):
            if kind == "add":
                additions += 1
            elif kind == "del":
                deletions += 1
        self.summary.setText(
            f"{record.file_path} · {record.change_type} · "
            f"{additions} additions · {deletions} deletions · {record.status}"
        )
        self.diff.clear()
        for kind, text in diff_lines(old, new):
            prefix = "+" if kind == "add" else "-" if kind == "del" else " "
            self.diff.append(prefix + text)

    def open_selected(self) -> None:
        record = self._selected_record()
        if record is not None:
            self.file_open_requested.emit(str(Path(self.project_root) / record.file_path))

    def accept_selected(self) -> None:
        record = self._selected_record()
        if record is not None and self.tracker.accept(record):
            self.refresh()
            self.changes_changed.emit()

    def reject_selected(self) -> None:
        record = self._selected_record()
        if record is None or not self.project_root:
            return
        ok, error = self.tracker.reject(record, Path(self.project_root))
        if not ok:
            QMessageBox.warning(self, "Cannot Reject Change", error)
        self.refresh()
        self.changes_changed.emit()

    def accept_all(self) -> None:
        task_id = str(self.task_combo.currentData() or "")
        if task_id:
            self.tracker.accept_task(task_id)
            self.refresh()
            self.changes_changed.emit()

    def reject_all(self) -> None:
        task_id = str(self.task_combo.currentData() or "")
        if not task_id or not self.project_root:
            return
        rejected, conflicts = self.tracker.reject_task(task_id, Path(self.project_root))
        if conflicts:
            QMessageBox.warning(
                self,
                "Conflicting Changes",
                f"{rejected} change(s) rejected.\n\n" + "\n".join(conflicts[:20]),
            )
        self.refresh()
        self.changes_changed.emit()
