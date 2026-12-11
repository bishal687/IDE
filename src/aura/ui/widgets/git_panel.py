"""Git status panel."""
from __future__ import annotations

from aura.integrations.git import GitAdapter, GitStatusEntry
from aura.ui.qt import (
    QColor,
    QFont,
    QHBoxLayout,
    QLabel,
    QPlainTextEdit,
    QPushButton,
    QSplitter,
    QSyntaxHighlighter,
    Qt,
    QTextCharFormat,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)
from aura.ui.theme.tokens import DARK as DEFAULT_TOKENS
from aura.ui.widgets.primitives import SectionHeader


class _DiffHighlighter(QSyntaxHighlighter):
    """Colors unified diff headers, hunk markers, additions, and deletions."""

    def __init__(self, document, tokens: dict) -> None:
        super().__init__(document)
        self._tokens = tokens

    def set_tokens(self, tokens: dict) -> None:
        self._tokens = tokens
        self.rehighlight()

    def highlightBlock(self, text: str) -> None:  # noqa: N802 (Qt API)
        if not text:
            return
        fmt = QTextCharFormat()
        if text.startswith(("diff --git", "index ", "--- ", "+++ ")):
            fmt.setForeground(QColor(self._tokens["text_muted"]))
            fmt.setFontWeight(QFont.Weight.Bold)
            self.setFormat(0, len(text), fmt)
        elif text.startswith("@@"):
            fmt.setForeground(QColor(self._tokens["accent_soft"]))
            fmt.setFontWeight(QFont.Weight.Bold)
            bg = QColor(self._tokens["accent"])
            bg.setAlpha(28)
            fmt.setBackground(bg)
            self.setFormat(0, len(text), fmt)
        elif text.startswith("+"):
            fmt.setForeground(QColor(self._tokens["success"]))
            bg = QColor(self._tokens["success"])
            bg.setAlpha(24)
            fmt.setBackground(bg)
            self.setFormat(0, len(text), fmt)
        elif text.startswith("-"):
            fmt.setForeground(QColor(self._tokens["error"]))
            bg = QColor(self._tokens["error"])
            bg.setAlpha(24)
            fmt.setBackground(bg)
            self.setFormat(0, len(text), fmt)


class GitPanel(QWidget):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._cwd = ""
        self._adapter: GitAdapter | None = None
        self._tokens: dict = DEFAULT_TOKENS
        self._build_ui()
        self.apply_theme(self._tokens)

    def apply_theme(self, tokens: dict) -> None:
        self._tokens = tokens
        self.diff_view.setStyleSheet(
            f"QPlainTextEdit {{ background:{tokens['editor_bg']}; color:{tokens['text']}; "
            f"border:1px solid {tokens['border']}; border-radius:8px; padding:10px; }}"
        )
        if hasattr(self, "_diff_highlighter"):
            self._diff_highlighter.set_tokens(tokens)
        self.refresh()

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        header_bar = QWidget()
        header_bar.setObjectName("panelToolbar")
        header = QHBoxLayout(header_bar)
        header.setContentsMargins(12, 8, 12, 8)
        header.setSpacing(8)
        header.addWidget(SectionHeader("Source Control"))
        self.status_label = QLabel("No git repository")
        self.status_label.setObjectName("mutedLabel")
        header.addWidget(self.status_label)
        header.addStretch()
        refresh_btn = QPushButton("Refresh")
        refresh_btn.setObjectName("compactButton")
        refresh_btn.setProperty("secondary", True)
        refresh_btn.clicked.connect(self.refresh)
        header.addWidget(refresh_btn)
        layout.addWidget(header_bar)

        body = QWidget()
        body_layout = QVBoxLayout(body)
        body_layout.setContentsMargins(12, 10, 12, 12)
        body_layout.setSpacing(8)

        splitter = QSplitter(self)
        splitter.setOrientation(Qt.Orientation.Vertical)

        self.tree = QTreeWidget()
        self.tree.setObjectName("flatTree")
        self.tree.setHeaderHidden(True)
        self.tree.setColumnCount(1)
        self.tree.itemClicked.connect(self._show_diff)
        splitter.addWidget(self.tree)

        self.diff_view = QPlainTextEdit()
        self.diff_view.setReadOnly(True)
        font = QFont("JetBrains Mono", 9)
        font.setStyleHint(QFont.StyleHint.Monospace)
        self.diff_view.setFont(font)
        self.diff_view.setPlaceholderText("Select a changed file to view its diff.")
        self._diff_highlighter = _DiffHighlighter(self.diff_view.document(), self._tokens)
        splitter.addWidget(self.diff_view)
        splitter.setSizes([200, 300])

        body_layout.addWidget(splitter, 1)
        layout.addWidget(body, 1)

    def _set_status_style(self, text: str, object_name: str, state: str = "") -> None:
        self.status_label.setText(text)
        self.status_label.setObjectName(object_name)
        if state:
            self.status_label.setProperty("state", state)
        self.status_label.style().unpolish(self.status_label)
        self.status_label.style().polish(self.status_label)

    def set_cwd(self, path: str) -> None:
        self._cwd = path
        self._adapter = GitAdapter(path) if path else None
        self.refresh()

    def refresh(self) -> None:
        self.tree.clear()
        self.diff_view.clear()
        if not self._adapter or not self._adapter.is_repo():
            self._set_status_style("No git repository", "mutedLabel")
            return
        try:
            status = self._adapter.status()
        except Exception as exc:
            self._set_status_style(f"Git error: {exc}", "chip", "fail")
            return
        branch_text = status.branch
        if status.ahead:
            branch_text += f" ↑{status.ahead}"
        if status.behind:
            branch_text += f" ↓{status.behind}"
        self._set_status_style(f"⎇ {branch_text}", "branchBadge")

        if not status.entries:
            item = QTreeWidgetItem(["Working tree clean"])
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
