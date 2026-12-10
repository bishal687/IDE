"""Output and problems panel."""
from __future__ import annotations

from aura.ui.qt import (
    QFont,
    QPlainTextEdit,
    QTableWidget,
    QTableWidgetItem,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)


class OutputPanel(QWidget):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        self.tabs = QTabWidget()
        self.tabs.setDocumentMode(True)
        layout.addWidget(self.tabs)

        self.output = QPlainTextEdit()
        self.output.setReadOnly(True)
        self.output.setFont(QFont("JetBrains Mono", 9))
        self.output.setObjectName("outputLog")
        self.output.setStyleSheet(
            "QPlainTextEdit#outputLog { background:#060609; color:#A8B4C8; "
            "border:none; padding:8px 12px; "
            "font-family:'JetBrains Mono','Cascadia Code','Consolas',monospace; "
            "font-size:9pt; }"
        )
        self.tabs.addTab(self.output, "Output")

        self.problems = QTableWidget(0, 4)
        self.problems.setHorizontalHeaderLabels(["Severity", "Message", "File", "Line"])
        self.problems.horizontalHeader().setStretchLastSection(True)
        self.problems.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.problems.setAlternatingRowColors(False)
        self.problems.verticalHeader().setVisible(False)
        self.problems.setShowGrid(False)
        self.tabs.addTab(self.problems, "Problems")

    def log(self, message: str, channel: str = "Output") -> None:
        if channel != "Output":
            idx = self._ensure_channel(channel)
            widget = self.tabs.widget(idx)
            if isinstance(widget, QPlainTextEdit):
                widget.appendPlainText(message)
                return
        self.output.appendPlainText(message)

    def _ensure_channel(self, name: str) -> int:
        for i in range(self.tabs.count()):
            if self.tabs.tabText(i) == name:
                return i
        editor = QPlainTextEdit()
        editor.setReadOnly(True)
        editor.setFont(QFont("JetBrains Mono", 9))
        editor.setObjectName("outputLog")
        editor.setStyleSheet(
            "QPlainTextEdit#outputLog { background:#060609; color:#A8B4C8; "
            "border:none; padding:8px 12px; "
            "font-family:'JetBrains Mono','Cascadia Code','Consolas',monospace; font-size:9pt; }"
        )
        self.tabs.addTab(editor, name)
        return self.tabs.count() - 1

    def add_problem(self, severity: str, message: str, file: str = "", line: str = "") -> None:
        row = self.problems.rowCount()
        self.problems.insertRow(row)
        self.problems.setItem(row, 0, QTableWidgetItem(severity))
        self.problems.setItem(row, 1, QTableWidgetItem(message))
        self.problems.setItem(row, 2, QTableWidgetItem(file))
        self.problems.setItem(row, 3, QTableWidgetItem(str(line)))

    def clear_problems(self) -> None:
        self.problems.setRowCount(0)
