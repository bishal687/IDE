"""Git status panel."""
from __future__ import annotations

from aura.integrations.git import GitAdapter, GitStatusEntry
from aura.ui.qt import (
    QHBoxLayout,
    QLabel,
    QPlainTextEdit,
    QPushButton,
    QSplitter,
    Qt,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)


class GitPanel(QWidget):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._cwd = ""
        self._adapter: GitAdapter | None = None
        self._tokens = None
        self._build_ui()

    def apply_theme(self, tokens: dict) -> None:
        self._tokens = tokens
        self.status_label.setStyleSheet(f"color:{tokens['text_muted']}; font-size:8pt;")
        self.diff_view.setStyleSheet(
            f"QPlainTextEdit {{ background:{tokens['editor_bg']}; color:{tokens['text']}; "
            f"border:1px solid {tokens['border']}; border-radius:8px; padding:6px; }}"
        )
        self.refresh()

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(4, 4, 4, 4)
        layout.setSpacing(4)

        header = QHBoxLayout()
        self.status_label = QLabel("No git repository")
        self.status_label.setObjectName("mutedLabel")
        header.addWidget(self.status_label)
        header.addStretch()
        refresh_btn = QPushButton("Refresh")
        refresh_btn.setProperty("secondary", True)
        refresh_btn.clicked.connect(self.refresh)
        header.addWidget(refresh_btn)
        layout.addLayout(header)

        splitter = QSplitter(self)
        splitter.setOrientation(Qt.Orientation.Vertical)

        self.tree = QTreeWidget()
        self.tree.setHeaderHidden(True)
        self.tree.setColumnCount(1)
        self.tree.itemClicked.connect(self._show_diff)
        splitter.addWidget(self.tree)

        self.diff_view = QPlainTextEdit()
        self.diff_view.setReadOnly(True)
        self.diff_view.setPlaceholderText("Select a changed file to view its diff.")
        splitter.addWidget(self.diff_view)
        splitter.setSizes([200, 300])

        layout.addWidget(splitter, 1)

    def set_cwd(self, path: str) -> None:
        self._cwd = path
        self._adapter = GitAdapter(path) if path else None
        self.refresh()

    def refresh(self) -> None:
        self.tree.clear()
        self.diff_view.clear()
        muted = self._tokens["text_muted"] if self._tokens else "#858585"
        text = self._tokens["text"] if self._tokens else "#d4d4d4"
        error = self._tokens["error"] if self._tokens else "#f44747"
        if not self._adapter or not self._adapter.is_repo():
            self.status_label.setText("No git repository")
            self.status_label.setStyleSheet(f"color:{muted};")
            return
        try:
            status = self._adapter.status()
        except Exception as exc:
            self.status_label.setText(f"Git error: {exc}")
            self.status_label.setStyleSheet(f"color:{error};")
            return
        branch_text = status.branch
        if status.ahead:
            branch_text += f" ↑{status.ahead}"
        if status.behind:
            branch_text += f" ↓{status.behind}"
        self.status_label.setText(branch_text)
        self.status_label.setStyleSheet(f"color:{text};")

        if not status.entries:
            item = QTreeWidgetItem(["Working tree clean"])
            item.setForeground(0, self.palette().mid())
            self.tree.addTopLevelItem(item)
            return

        staged_items = []
        unstaged_items = []
        for e in status.entries:
            label = self._label_for(e)
            item = QTreeWidgetItem([label])
            item.setData(0, 256, e.path)
            item.setData(0, 257, e.index_status not in (" ", "?"))
            if e.index_status not in (" ", "?"):
                staged_items.append(item)
            if e.worktree_status != " ":
                unstaged_items.append(item)
        if staged_items:
            root = QTreeWidgetItem([f"Staged ({len(staged_items)})"])
            for item in staged_items:
                root.addChild(item)
            self.tree.addTopLevelItem(root)
            root.setExpanded(True)
        if unstaged_items:
            root = QTreeWidgetItem([f"Unstaged ({len(unstaged_items)})"])
            for item in unstaged_items:
                root.addChild(item)
            self.tree.addTopLevelItem(root)
            root.setExpanded(True)

    def _label_for(self, e: GitStatusEntry) -> str:
        code_map = {
            "M": "modified",
            "A": "added",
            "D": "deleted",
            "R": "renamed",
            "C": "copied",
            "U": "updated",
            "?": "untracked",
        }
        idx = code_map.get(e.index_status, e.index_status)
        wt = code_map.get(e.worktree_status, e.worktree_status)
        if e.index_status != " " and e.worktree_status != " ":
            return f"{e.path}  ({idx})" if idx == wt else f"{e.path}  ({idx}, {wt})"
        if e.index_status != " ":
            return f"{e.path}  ({idx})"
        return f"{e.path}  ({wt})"

    def _show_diff(self, item: QTreeWidgetItem, _column: int) -> None:
        path = item.data(0, 256)
        staged = bool(item.data(0, 257))
        if not path or not self._adapter:
            return
        try:
            diff_text = self._adapter.diff(path, staged=staged)
        except Exception as exc:
            diff_text = f"Error loading diff: {exc}"
        self.diff_view.setPlainText(diff_text)
