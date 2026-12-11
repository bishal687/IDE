"""Command palette and quick-open dialog.

Modeled on VS Code's Ctrl+Shift+P command palette and Ctrl+P quick open.
"""
from __future__ import annotations

import os
from pathlib import Path

from aura.ui.qt import (
    QDialog,
    QFrame,
    QKeySequence,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QShortcut,
    QVBoxLayout,
    QWidget,
)


def _fuzzy_score(query: str, text: str) -> int:
    """Simple fuzzy-match score. Higher is better."""
    if not query:
        return 1
    query = query.lower()
    text = text.lower()
    if query in text:
        return 100 + len(text) - len(query)
    qi = 0
    for ch in text:
        if qi < len(query) and ch == query[qi]:
            qi += 1
    return 50 if qi == len(query) else 0


class CommandPalette(QDialog):
    """Modal fuzzy command palette."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Command Palette")
        self.setMinimumSize(560, 420)
        self._commands: list[tuple[str, str, callable]] = []  # (id, label, callback)
        self._build_ui()

    def _build_ui(self) -> None:
        outer = QVBoxLayout(self)
        outer.setContentsMargins(12, 12, 12, 12)
        outer.setSpacing(0)

        container = QFrame()
        container.setObjectName("paletteContainer")
        layout = QVBoxLayout(container)
        layout.setContentsMargins(14, 12, 14, 12)
        layout.setSpacing(10)

        title = QLabel("Command Palette")
        title.setObjectName("panelTitle")
        layout.addWidget(title)

        self.input = QLineEdit()
        self.input.setObjectName("paletteInput")
        self.input.setPlaceholderText("Type a command or action…")
        self.input.textChanged.connect(self._filter)
        self.input.returnPressed.connect(self._activate_current)
        layout.addWidget(self.input)

        self.list = QListWidget()
        self.list.setObjectName("paletteList")
        self.list.setAlternatingRowColors(False)
        self.list.itemActivated.connect(self._on_item_activated)
        layout.addWidget(self.list, 1)

        outer.addWidget(container)
        self._close_shortcut = QShortcut(QKeySequence("Esc"), self)
        self._close_shortcut.activated.connect(self.reject)

    def add_command(self, id: str, label: str, callback) -> None:
        self._commands.append((id, label, callback))

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        self._filter()
        self.input.setFocus()
        self.input.selectAll()

    def _filter(self) -> None:
        query = self.input.text().strip()
        scored = []
        for _id, label, callback in self._commands:
            score = _fuzzy_score(query, label)
            if score:
                scored.append((score, label, callback))
        scored.sort(reverse=True)
        self.list.clear()
        for _, label, callback in scored[:30]:
            item = QListWidgetItem(label)
            item.setData(256, callback)
            self.list.addItem(item)
        if self.list.count():
            self.list.setCurrentRow(0)

    def _activate_current(self) -> None:
        item = self.list.currentItem()
        self._on_item_activated(item)

    def _on_item_activated(self, item: QListWidgetItem | None) -> None:
        if item is None:
            return
        callback = item.data(256)
        self.accept()
        if callback:
            callback()


class QuickOpenDialog(QDialog):
    """Quick-open a file by fuzzy name."""

    file_selected = None  # type: ignore — set by caller via constructor callback

    def __init__(self, root: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Quick Open")
        self.setMinimumSize(560, 420)
        self._root = root
        self._files: list[str] = []
        self._build_ui()
        self._index_files()

    def _build_ui(self) -> None:
        outer = QVBoxLayout(self)
        outer.setContentsMargins(12, 12, 12, 12)
        outer.setSpacing(0)

        container = QFrame()
        container.setObjectName("paletteContainer")
        layout = QVBoxLayout(container)
        layout.setContentsMargins(14, 12, 14, 12)
        layout.setSpacing(10)

        title = QLabel("Quick Open")
        title.setObjectName("panelTitle")
        layout.addWidget(title)

        self.input = QLineEdit()
        self.input.setObjectName("paletteInput")
        self.input.setPlaceholderText("Type a file name to open…")
        self.input.textChanged.connect(self._filter)
        self.input.returnPressed.connect(self._activate_current)
        layout.addWidget(self.input)

        self.list = QListWidget()
        self.list.setObjectName("paletteList")
        self.list.setAlternatingRowColors(False)
        self.list.itemActivated.connect(self._on_item_activated)
        layout.addWidget(self.list, 1)

        outer.addWidget(container)
        self._close_shortcut = QShortcut(QKeySequence("Esc"), self)
        self._close_shortcut.activated.connect(self.reject)

    def _index_files(self) -> None:
        skip = {".git", "__pycache__", "node_modules", ".venv", "venv", "dist", "build"}
        self._files = []
        if not self._root or not Path(self._root).is_dir():
            return
        for dirpath, dirs, files in os.walk(self._root):
            dirs[:] = [d for d in dirs if d not in skip]
            for f in files:
                self._files.append(str(Path(dirpath) / f))

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        self._filter()
        self.input.setFocus()

    def _filter(self) -> None:
        query = self.input.text().strip()
        scored = []
        for path in self._files:
            rel = os.path.relpath(path, self._root)
            score = _fuzzy_score(query, rel)
            if score:
                scored.append((score, rel, path))
        scored.sort(reverse=True)
        self.list.clear()
        for _, rel, path in scored[:50]:
            item = QListWidgetItem(rel)
            item.setData(256, path)
            self.list.addItem(item)
        if self.list.count():
            self.list.setCurrentRow(0)

    def _activate_current(self) -> None:
        item = self.list.currentItem()
        self._on_item_activated(item)

    def _on_item_activated(self, item: QListWidgetItem | None) -> None:
        if item is None:
            return
        path = item.data(256)
        self.accept()
        if path and self.file_selected:
            self.file_selected(str(path))
