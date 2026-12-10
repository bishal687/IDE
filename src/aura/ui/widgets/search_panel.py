"""Search panel for workspace text search."""
from __future__ import annotations

import os
from pathlib import Path

from aura.ui.qt import (
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QObject,
    QPushButton,
    QRunnable,
    QThreadPool,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
    Signal,
    Slot,
)


class SearchSignals(QObject):
    result = Signal(str, int, str)
    finished = Signal(int)
    error = Signal(str)


class SearchWorker(QRunnable):
    def __init__(self, root: str, query: str) -> None:
        super().__init__()
        self.root = root
        self.query = query
        self.signals = SearchSignals()
        self._cancelled = False

    def cancel(self) -> None:
        self._cancelled = True

    def run(self) -> None:
        count = 0
        try:
            q = self.query.lower()
            skip_dirs = {".git", "__pycache__", "node_modules", ".venv", "venv", "dist", "build"}
            for dirpath, dirs, files in os.walk(self.root):
                dirs[:] = [d for d in dirs if d not in skip_dirs]
                if self._cancelled:
                    break
                for name in files:
                    if self._cancelled:
                        break
                    path = Path(dirpath) / name
                    try:
                        if path.stat().st_size > 1_000_000:
                            continue
                        text = path.read_text(encoding="utf-8", errors="ignore")
                    except Exception:
                        continue
                    for i, line in enumerate(text.splitlines(), 1):
                        if q in line.lower():
                            self.signals.result.emit(str(path), i, line.strip()[:300])
                            count += 1
                            if count >= 500:
                                self.signals.finished.emit(count)
                                return
            self.signals.finished.emit(count)
        except Exception as exc:
            self.signals.error.emit(str(exc))


class SearchPanel(QWidget):
    file_open_requested = Signal(str, int)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._root = ""
        self._pool = QThreadPool.globalInstance()
        self._worker: SearchWorker | None = None
        self._build_ui()

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(4, 4, 4, 4)

        row = QHBoxLayout()
        self.query_edit = QLineEdit()
        self.query_edit.setPlaceholderText("Search in workspace...")
        self.query_edit.returnPressed.connect(self.start_search)
        row.addWidget(self.query_edit)
        self.search_btn = QPushButton("Search")
        self.search_btn.clicked.connect(self.start_search)
        row.addWidget(self.search_btn)
        layout.addLayout(row)

        self.status = QLabel("Ready")
        layout.addWidget(self.status)

        self.results = QTreeWidget()
        self.results.setHeaderLabels(["File", "Line", "Text"])
        self.results.setColumnWidth(0, 260)
        self.results.setColumnWidth(1, 50)
        self.results.itemDoubleClicked.connect(self._open_result)
        layout.addWidget(self.results, 1)

    def set_root(self, path: str) -> None:
        self._root = path

    def start_search(self) -> None:
        query = self.query_edit.text().strip()
        if not query or not self._root:
            self.status.setText("Open a workspace and enter a query.")
            return
        self.results.clear()
        self.status.setText("Searching...")
        self.search_btn.setEnabled(False)
        worker = SearchWorker(self._root, query)
        worker.signals.result.connect(self._add_result)
        worker.signals.finished.connect(self._on_finished)
        worker.signals.error.connect(self._on_error)
        self._worker = worker
        self._pool.start(worker)

    @Slot(str, int, str)
    def _add_result(self, path: str, line: int, text: str) -> None:
        rel = os.path.relpath(path, self._root) if self._root else path
        item = QTreeWidgetItem([rel, str(line), text])
        item.setToolTip(0, path)
        item.setData(0, 256, path)
        item.setData(1, 256, line)
        self.results.addTopLevelItem(item)

    @Slot(int)
    def _on_finished(self, count: int) -> None:
        self.search_btn.setEnabled(True)
        self.status.setText(f"{count} result(s)")

    @Slot(str)
    def _on_error(self, err: str) -> None:
        self.search_btn.setEnabled(True)
        self.status.setText(f"Error: {err}")

    def _open_result(self, item: QTreeWidgetItem) -> None:
        path = item.data(0, 256)
        line = item.data(1, 256)
        if path:
            self.file_open_requested.emit(str(path), int(line or 1))
