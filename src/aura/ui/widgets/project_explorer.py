"""Project explorer widget with context-menu file operations."""
from __future__ import annotations

import os
import shutil
from pathlib import Path

from aura.ui.qt import (
    QDir,
    QFileSystemModel,
    QInputDialog,
    QLineEdit,
    QMenu,
    QMessageBox,
    QModelIndex,
    QSortFilterProxyModel,
    Qt,
    QTreeView,
    QVBoxLayout,
    QWidget,
    Signal,
)

IGNORED_DIRS = {
    ".git", "__pycache__", "node_modules", ".venv", "venv", "dist", "build",
    ".pytest_cache", ".mypy_cache", ".ruff_cache", ".idea", ".vscode", ".next", ".cache",
}


class _ExplorerProxyModel(QSortFilterProxyModel):
    """Hide directories we never want to browse."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setFilterCaseSensitivity(Qt.CaseSensitivity.CaseInsensitive)
        self.setRecursiveFilteringEnabled(True)

    def filterAcceptsRow(self, source_row: int, source_parent: QModelIndex) -> bool:
        model = self.sourceModel()
        if model is None:
            return True
        idx = model.index(source_row, 0, source_parent)
        name = model.fileName(idx)
        if name in IGNORED_DIRS:
            return False
        return super().filterAcceptsRow(source_row, source_parent)


class ProjectExplorer(QWidget):
    file_open_requested = Signal(str)
    file_created = Signal(str)
    file_renamed = Signal(str, str)  # old_path, new_path
    file_deleted = Signal(str)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._root = ""
        self._build_ui()

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        # ── Filter bar ────────────────────────────────────────────────
        self.filter_edit = QLineEdit()
        self.filter_edit.setObjectName("searchBar")
        self.filter_edit.setPlaceholderText("⌕  Filter files…")
        self.filter_edit.setClearButtonEnabled(True)
        self.filter_edit.textChanged.connect(self._on_filter_changed)
        filter_wrapper = QWidget()
        filter_wrapper.setObjectName("explorerFilterBar")
        from aura.ui.qt import QHBoxLayout as _HBox
        fw = _HBox(filter_wrapper)
        fw.setContentsMargins(10, 8, 10, 8)
        fw.addWidget(self.filter_edit)
        layout.addWidget(filter_wrapper)

        self.model = QFileSystemModel(self)
        self.model.setRootPath("")
        self.model.setFilter(QDir.Filter.AllDirs | QDir.Filter.Files | QDir.Filter.NoDotAndDotDot)

        self.proxy = _ExplorerProxyModel(self)
        self.proxy.setSourceModel(self.model)
        self.proxy.setFilterKeyColumn(0)

        self.tree = QTreeView()
        self.tree.setObjectName("explorerTree")
        self.tree.setModel(self.proxy)
        self.tree.setHeaderHidden(True)
        self.tree.setIndentation(14)
        self.tree.setAnimated(True)
        self.tree.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.tree.customContextMenuRequested.connect(self._on_context_menu)
        for col in range(1, 4):
            self.tree.hideColumn(col)
        self.tree.doubleClicked.connect(self._on_double_clicked)
        self.tree.setExpandsOnDoubleClick(True)
        layout.addWidget(self.tree, 1)

    def set_root(self, path: str) -> None:
        self._root = path
        src_index = self.model.setRootPath(path)
        proxy_index = self.proxy.mapFromSource(src_index)
        self.tree.setRootIndex(proxy_index)

    def _src_index(self, index: QModelIndex) -> QModelIndex:
        return self.proxy.mapToSource(index)

    def _file_path(self, index: QModelIndex) -> str:
        return self.model.filePath(self._src_index(index))

    def _selected_path(self) -> str | None:
        indexes = self.tree.selectedIndexes()
        if not indexes:
            return self._root or None
        return self._file_path(indexes[0])

    def _on_filter_changed(self, text: str) -> None:
        self.proxy.setFilterFixedString(text)

    def _on_double_clicked(self, index: QModelIndex) -> None:
        path = self._file_path(index)
        if Path(path).is_file():
            self.file_open_requested.emit(path)

    # -- context menu --------------------------------------------------
    def _on_context_menu(self, pos) -> None:
        index = self.tree.indexAt(pos)
        path = self._file_path(index) if index.isValid() else self._root
        if not path:
            return

        menu = QMenu(self)
        if index.isValid() and Path(path).is_file():
            menu.addAction("Open", lambda: self.file_open_requested.emit(path))
            menu.addSeparator()
        menu.addAction("New File...", lambda: self._new_item(path, file=True))
        menu.addAction("New Folder...", lambda: self._new_item(path, file=False))
        if index.isValid():
            menu.addSeparator()
            menu.addAction("Rename...", lambda: self._rename_item(path))
            menu.addAction("Delete", lambda: self._delete_item(path))
            menu.addSeparator()
            menu.addAction("Copy Path", lambda: self._copy_path(path))
            menu.addAction("Reveal in Explorer", lambda: self._reveal(path))
        menu.addSeparator()
        menu.addAction("Refresh", self.refresh)
        menu.exec(self.tree.viewport().mapToGlobal(pos))

    def _new_item(self, base_path: str, file: bool) -> None:
        base = Path(base_path)
        parent = base if base.is_dir() else base.parent
        prompt = "New file name:" if file else "New folder name:"
        name, ok = QInputDialog.getText(self, "New Item", prompt)
        if not ok or not name:
            return
        target = parent / name
        if target.exists():
            QMessageBox.warning(self, "Already exists", f"{target} already exists.")
            return
        try:
            if file:
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_text("", encoding="utf-8")
            else:
                target.mkdir(parents=True)
        except OSError as exc:
            QMessageBox.critical(self, "Error", str(exc))
            return
        self.file_created.emit(str(target))

    def _rename_item(self, path: str) -> None:
        target = Path(path)
        new_name, ok = QInputDialog.getText(self, "Rename", "New name:", text=target.name)
        if not ok or not new_name or new_name == target.name:
            return
        new_path = target.with_name(new_name)
        if new_path.exists():
            QMessageBox.warning(self, "Already exists", f"{new_path} already exists.")
            return
        try:
            target.rename(new_path)
        except OSError as exc:
            QMessageBox.critical(self, "Error", str(exc))
            return
        self.file_renamed.emit(str(target), str(new_path))

    def _delete_item(self, path: str) -> None:
        target = Path(path)
        reply = QMessageBox.question(
            self, "Delete",
            f"Permanently delete '{target.name}'?\n\nThis cannot be undone.",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if reply != QMessageBox.StandardButton.Yes:
            return
        try:
            if target.is_dir():
                shutil.rmtree(target)
            else:
                target.unlink()
        except OSError as exc:
            QMessageBox.critical(self, "Error", str(exc))
            return
        self.file_deleted.emit(str(target))

    def _copy_path(self, path: str) -> None:
        from aura.ui.qt import QClipboard, QGuiApplication

        QGuiApplication.clipboard().setText(path, QClipboard.Mode.Clipboard)

    def _reveal(self, path: str) -> None:
        import subprocess

        if os.name == "nt":
            subprocess.run(["explorer", "/select,", str(Path(path).resolve())])
        else:
            subprocess.run(["open", "-R", str(Path(path).resolve())])

    def refresh(self) -> None:
        self.model.setRootPath("")
        if self._root:
            self.set_root(self._root)
