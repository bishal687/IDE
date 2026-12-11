"""Session history for the open project, backed by the real database."""
from __future__ import annotations

import time

from aura.storage.db import SessionRecord, Storage
from aura.ui.qt import (
    QAbstractItemView,
    QDialog,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)


def session_title(record: SessionRecord) -> str:
    for message in record.messages:
        if message.get("role") == "user":
            text = " ".join(str(message.get("content", "")).split())
            if text:
                return text[:90]
    return "Untitled session"


class HistoryDialog(QDialog):
    """Lists stored sessions. Open loads one; Delete removes it."""

    def __init__(
        self,
        storage: Storage,
        workspace_root: str,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._storage = storage
        self._root = workspace_root
        self._records: list[SessionRecord] = []
        self.chosen_id = ""
        self.setWindowTitle("Session History")
        self.resize(740, 460)
        self._build_ui()
        self._reload()

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        banner = QFrame()
        banner.setObjectName("dialogHeader")
        banner_layout = QVBoxLayout(banner)
        banner_layout.setContentsMargins(18, 14, 18, 14)
        banner_layout.setSpacing(2)
        title = QLabel("Session History")
        title.setObjectName("dialogTitle")
        subtitle = QLabel("Resume or manage saved conversations for the active workspace.")
        subtitle.setObjectName("mutedLabel")
        banner_layout.addWidget(title)
        banner_layout.addWidget(subtitle)
        layout.addWidget(banner)

        body = QWidget()
        body_layout = QVBoxLayout(body)
        body_layout.setContentsMargins(18, 14, 18, 16)
        body_layout.setSpacing(10)

        self.filter = QLineEdit()
        self.filter.setObjectName("searchBar")
        self.filter.setClearButtonEnabled(True)
        self.filter.setPlaceholderText("⌕  Filter by task text or mode…")
        self.filter.textChanged.connect(self._fill)
        body_layout.addWidget(self.filter)

        self.table = QTableWidget(0, 4)
        self.table.setObjectName("flatTable")
        self.table.setHorizontalHeaderLabels(["Task", "Mode", "Messages", "Updated"])
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.verticalHeader().setVisible(False)
        self.table.setShowGrid(False)
        header = self.table.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        for column in (1, 2, 3):
            header.setSectionResizeMode(column, QHeaderView.ResizeMode.ResizeToContents)
        self.table.cellDoubleClicked.connect(lambda _r, _c: self._open())
        body_layout.addWidget(self.table, 1)

        self.note = QLabel("")
        self.note.setObjectName("contextNote")
        body_layout.addWidget(self.note)

        row = QHBoxLayout()
        row.setSpacing(8)
        self.open_btn = QPushButton("Open session")
        self.open_btn.setProperty("primary", True)
        self.open_btn.clicked.connect(self._open)
        self.delete_btn = QPushButton("Delete")
        self.delete_btn.setProperty("danger", True)
        self.delete_btn.clicked.connect(self._delete)
        close_btn = QPushButton("Close")
        close_btn.setProperty("secondary", True)
        close_btn.clicked.connect(self.reject)
        row.addWidget(self.open_btn)
        row.addWidget(self.delete_btn)
        row.addStretch()
        row.addWidget(close_btn)
        body_layout.addLayout(row)
        layout.addWidget(body, 1)

    def _reload(self) -> None:
        if not self._root:
            self._records = []
        else:
            # Hide drafts that have no user or assistant turn yet.
            self._records = [
                record for record in self._storage.list_sessions(self._root)
                if any(m.get("role") in ("user", "assistant") for m in record.messages)
            ]
        self._fill()

    def _fill(self) -> None:
        needle = self.filter.text().strip().lower()
        rows = [
            r for r in self._records
            if not needle
            or needle in session_title(r).lower()
            or needle in r.mode.lower()
        ]
        self.table.setRowCount(len(rows))
        for index, record in enumerate(rows):
            stamp = (
                time.strftime("%Y-%m-%d %H:%M", time.localtime(record.updated_at))
                if record.updated_at
                else "—"
            )
            values = (
                session_title(record),
                record.mode,
                str(sum(1 for m in record.messages if m.get("role") != "system")),
                stamp,
            )
            for column, value in enumerate(values):
                item = QTableWidgetItem(value)
                item.setData(256, record.id)  # Qt.UserRole
                self.table.setItem(index, column, item)
        self.note.setText(
            "" if rows else ("No saved sessions for this project."
                             if self._root else "Open a project to see its sessions.")
        )
        self.open_btn.setEnabled(bool(rows))
        self.delete_btn.setEnabled(bool(rows))

    def _selected(self) -> SessionRecord | None:
        row = self.table.currentRow()
        if row < 0:
            return None
        item = self.table.item(row, 0)
        session_id = item.data(256) if item is not None else None
        return next((r for r in self._records if r.id == session_id), None)

    def _open(self) -> None:
        record = self._selected()
        if record is None:
            return
        self.chosen_id = record.id
        self.accept()

    def _delete(self) -> None:
        record = self._selected()
        if record is None:
            return
        answer = QMessageBox.question(
            self,
            "Delete session",
            f"Delete this saved session?\n\n{session_title(record)}",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if answer != QMessageBox.StandardButton.Yes:
            return
        self._storage.delete_session(record.id)
        self._reload()
