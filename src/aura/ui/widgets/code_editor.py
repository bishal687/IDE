"""Code editor: QPlainTextEdit with line numbers, Pygments highlighting, and find/replace."""
from __future__ import annotations

from pathlib import Path

from aura.ui.qt import (
    QAction,
    QColor,
    QFont,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPainter,
    QPlainTextEdit,
    QPushButton,
    Qt,
    QTextCursor,
    QTextDocument,
    QVBoxLayout,
    QWidget,
    Signal,
)
from aura.ui.theme.tokens import DARK as DEFAULT_TOKENS
from aura.ui.widgets.highlighter import HAVE_PYGMENTS, PygmentsHighlighter

MAX_HIGHLIGHT_BYTES = 2_000_000

PAIRS = {"(": ")", "[": "]", "{": "}", '"': '"', "'": "'"}


class _LineNumberArea(QWidget):
    def __init__(self, editor: CodeEditorWidget) -> None:
        super().__init__(editor)
        self._editor = editor

    def sizeHint(self):  # noqa: N802
        return self._editor.line_number_area_size()

    def paintEvent(self, event):  # noqa: N802
        self._editor.paint_line_numbers(event)


class CodeEditorWidget(QPlainTextEdit):
    """The raw text widget; use :class:`CodeEditor` from the UI layer."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._gutter = _LineNumberArea(self)
        self._gutter_bg = QColor(DEFAULT_TOKENS["gutter_bg"])
        self._gutter_fg = QColor(DEFAULT_TOKENS["gutter_fg"])
        self._gutter_current = QColor(DEFAULT_TOKENS["gutter_current"])
        self._current_line_bg = QColor(DEFAULT_TOKENS["current_line"])
        self.apply_theme(DEFAULT_TOKENS)

        font = QFont("JetBrains Mono", 11)
        font.setStyleHint(QFont.StyleHint.Monospace)
        self.setFont(font)
        self.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)
        self.setTabStopDistance(4 * self.fontMetrics().horizontalAdvance(" "))

        self.blockCountChanged.connect(self._update_gutter_width)
        self.updateRequest.connect(self._on_update_request)
        self.cursorPositionChanged.connect(self._highlight_current_line)

        self._update_gutter_width(0)
        self._highlight_current_line()

    # -- theme ---------------------------------------------------------
    def apply_theme(self, tokens: dict) -> None:
        self._gutter_bg = QColor(tokens["gutter_bg"])
        self._gutter_fg = QColor(tokens["gutter_fg"])
        self._gutter_current = QColor(tokens["gutter_current"])
        self._current_line_bg = QColor(tokens["current_line"])
        self.setStyleSheet(
            f"QPlainTextEdit {{ background:{tokens['editor_bg']}; color:{tokens['editor_fg']}; "
            f"border:none; padding:6px 4px; selection-background-color:{tokens['selection']}; "
            f"selection-color:{tokens['text']}; }}"
        )
        self._gutter.update()
        self.viewport().update()

    # -- gutter --------------------------------------------------------
    def line_number_area_size(self):
        from aura.ui.qt import QSize

        digits = max(3, len(str(max(1, self.blockCount()))))
        return QSize(14 + self.fontMetrics().horizontalAdvance("9") * digits, 0)

    def _update_gutter_width(self, _count: int) -> None:
        self.setViewportMargins(self.line_number_area_size().width(), 0, 0, 0)

    def _on_update_request(self, rect, dy: int) -> None:
        if dy:
            self._gutter.scroll(0, dy)
        else:
            self._gutter.update(0, rect.y(), self._gutter.width(), rect.height())
        if rect.contains(self.viewport().rect()):
            self._update_gutter_width(0)

    def resizeEvent(self, event):  # noqa: N802
        super().resizeEvent(event)
        cr = self.contentsRect()
        self._gutter.setGeometry(cr.left(), cr.top(), self.line_number_area_size().width(), cr.height())

    def paintEvent(self, event):  # noqa: N802
        # Paint the current-line band first, then let Qt draw the text on top.
        painter = QPainter(self.viewport())
        block = self.textCursor().block()
        if block.isValid():
            top = round(self.blockBoundingGeometry(block).translated(self.contentOffset()).top())
            height = round(self.blockBoundingRect(block).height())
            painter.fillRect(0, top, self.viewport().width(), height, self._current_line_bg)
        painter.end()
        super().paintEvent(event)

    def paint_line_numbers(self, event) -> None:
        painter = QPainter(self._gutter)
        painter.fillRect(event.rect(), self._gutter_bg)
        painter.setFont(self.font())

        block = self.firstVisibleBlock()
        block_number = block.blockNumber()
        top = round(self.blockBoundingGeometry(block).translated(self.contentOffset()).top())
        bottom = top + round(self.blockBoundingRect(block).height())
        current = self.textCursor().blockNumber()
        width = self._gutter.width() - 8

        while block.isValid() and top <= event.rect().bottom():
            if block.isVisible() and bottom >= event.rect().top():
                number = str(block_number + 1)
                painter.setPen(self._gutter_fg if block_number != current else self._gutter_current)
                painter.drawText(0, top, width, self.fontMetrics().height(),
                                 int(Qt.AlignmentFlag.AlignRight), number)
            block = block.next()
            top = bottom
            bottom = top + round(self.blockBoundingRect(block).height())
            block_number += 1

    # -- current line --------------------------------------------------
    def _highlight_current_line(self) -> None:
        # PySide6 exposes ExtraSelection only on QTextEdit, so build a light
        # full-width background by painting behind the cursor's block instead.
        self.viewport().update()

    # -- editing helpers -----------------------------------------------
    def keyPressEvent(self, event):  # noqa: N802
        key = event.key()
        text = event.text()

        # Auto-indent: keep the current indentation, add one level after a block opener
        if key in (int(Qt.Key.Key_Return), int(Qt.Key.Key_Enter)):
            cursor = self.textCursor()
            line = cursor.block().text()[: cursor.positionInBlock()]
            indent = line[: len(line) - len(line.lstrip())]
            if line.rstrip().endswith(":"):
                indent += " " * self.tab_width()
            super().keyPressEvent(event)
            self.insertPlainText(indent)
            return

        if text and text in PAIRS:
            cursor = self.textCursor()
            if cursor.hasSelection():
                selected = cursor.selectedText()
                cursor.insertText(f"{text}{selected}{PAIRS[text]}")
                return
            if text in ('"', "'"):
                after = cursor.block().text()[cursor.positionInBlock(): cursor.positionInBlock() + 1]
                if after == text:
                    cursor.movePosition(QTextCursor.MoveOperation.Right)
                    self.setTextCursor(cursor)
                    return
            super().keyPressEvent(event)
            self.insertPlainText(PAIRS[text])
            cursor = self.textCursor()
            cursor.movePosition(QTextCursor.MoveOperation.Left)
            self.setTextCursor(cursor)
            return

        # Tab inserts spaces instead of a tab character
        if key == int(Qt.Key.Key_Tab) and not event.modifiers():
            self.insertPlainText(" " * self.tabStopDistance())
            return

        super().keyPressEvent(event)

    def contextMenuEvent(self, event):  # noqa: N802
        menu = self.createStandardContextMenu()
        parent_editor = self.parent()
        if isinstance(parent_editor, CodeEditor):
            menu.addSeparator()
            ai_menu = menu.addMenu("Agent Actions")
            actions = [
                ("Explain with Agent", "explain"),
                ("Review for Bugs", "review"),
                ("Refactor Code", "refactor"),
                ("Generate Docstrings", "docs"),
            ]
            for label, action_id in actions:
                act = QAction(label, menu)
                act.triggered.connect(
                    lambda _checked=False, aid=action_id, ed=parent_editor: ed._emit_ai_action(aid)
                )
                ai_menu.addAction(act)
        menu.exec(event.globalPos())


class CodeEditor(QWidget):
    """Tab content widget: text area + optional find bar."""

    text_changed = Signal()
    cursor_position_changed = Signal(int, int)
    save_requested = Signal()
    ai_action_requested = Signal(str, str, str)  # action, file_path, code

    def __init__(
        self,
        path: str | None = None,
        parent: QWidget | None = None,
        tokens: dict | None = None,
    ) -> None:
        super().__init__(parent)
        self.path = path
        self._dirty = False
        self._tokens = tokens or DEFAULT_TOKENS
        self._highlighter: PygmentsHighlighter | None = None
        self._build_ui()
        self.apply_theme(self._tokens)
        if path:
            self.load(path)

    def apply_theme(self, tokens: dict) -> None:
        self._tokens = tokens
        self.editor.apply_theme(tokens)
        if self._highlighter is not None:
            self._highlighter.set_colors(tokens["syntax"])

    # -- construction --------------------------------------------------
    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        self.find_bar = self._build_find_bar()
        self.find_bar.setVisible(False)
        layout.addWidget(self.find_bar)

        self.editor = CodeEditorWidget(self)
        self.editor.textChanged.connect(self._on_changed)
        self.editor.cursorPositionChanged.connect(self._emit_cursor)
        layout.addWidget(self.editor, 1)

        if HAVE_PYGMENTS:
            self._highlighter = PygmentsHighlighter(self.editor.document(), self.path)

    def _build_find_bar(self) -> QWidget:
        bar = QWidget()
        bar.setObjectName("find_bar")
        row = QHBoxLayout(bar)
        row.setContentsMargins(10, 6, 10, 6)
        row.setSpacing(6)

        self.find_edit = QLineEdit()
        self.find_edit.setPlaceholderText("Find in file…")
        self.find_edit.setMaximumWidth(260)
        self.find_edit.returnPressed.connect(self.find_next)
        self.find_edit.textChanged.connect(self._refresh_match_count)

        self.replace_edit = QLineEdit()
        self.replace_edit.setPlaceholderText("Replace with…")
        self.replace_edit.setMaximumWidth(260)
        self.replace_edit.returnPressed.connect(self.replace_current)

        self.match_label = QLabel("")
        self.match_label.setObjectName("mutedLabel")

        prev_btn = QPushButton("↑")
        prev_btn.setObjectName("compactButton")
        prev_btn.setProperty("secondary", True)
        prev_btn.setFixedWidth(28)
        prev_btn.clicked.connect(self.find_prev)
        next_btn = QPushButton("↓")
        next_btn.setObjectName("compactButton")
        next_btn.setProperty("secondary", True)
        next_btn.setFixedWidth(28)
        next_btn.clicked.connect(self.find_next)
        replace_btn = QPushButton("Replace")
        replace_btn.setObjectName("compactButton")
        replace_btn.setProperty("secondary", True)
        replace_btn.clicked.connect(self.replace_current)
        replace_all_btn = QPushButton("All")
        replace_all_btn.setObjectName("compactButton")
        replace_all_btn.setProperty("secondary", True)
        replace_all_btn.clicked.connect(self.replace_all)
        close_btn = QPushButton("✕")
        close_btn.setObjectName("compactButton")
        close_btn.setProperty("secondary", True)
        close_btn.setFixedWidth(28)
        close_btn.clicked.connect(lambda: self.find_bar.setVisible(False))

        for w in (self.find_edit, prev_btn, next_btn, self.match_label, self.replace_edit,
                  replace_btn, replace_all_btn, close_btn):
            row.addWidget(w)
        row.addStretch()
        return bar

    # -- public API ----------------------------------------------------
    def toggle_find(self) -> None:
        visible = not self.find_bar.isVisible()
        self.find_bar.setVisible(visible)
        if visible:
            cursor = self.editor.textCursor()
            if cursor.hasSelection():
                self.find_edit.setText(cursor.selectedText())
            self.find_edit.setFocus()
            self.find_edit.selectAll()

    def find_next(self) -> None:
        self._do_find(backwards=False)

    def find_prev(self) -> None:
        self._do_find(backwards=True)

    def _do_find(self, backwards: bool) -> None:
        needle = self.find_edit.text()
        if not needle:
            return
        flags = QTextDocument.FindFlag.FindBackward if backwards else QTextDocument.FindFlag(0)
        if not self.editor.find(needle, flags):
            # wrap around
            cursor = self.editor.textCursor()
            cursor.movePosition(
                QTextCursor.MoveOperation.End if backwards else QTextCursor.MoveOperation.Start
            )
            self.editor.setTextCursor(cursor)
            self.editor.find(needle, flags)

    def _refresh_match_count(self) -> None:
        needle = self.find_edit.text()
        if not needle:
            self.match_label.setText("")
            return
        count = self.editor.toPlainText().count(needle)
        self.match_label.setText(f"{count} match{'es' if count != 1 else ''}")

    def replace_current(self) -> None:
        cursor = self.editor.textCursor()
        if cursor.hasSelection() and cursor.selectedText() == self.find_edit.text():
            cursor.insertText(self.replace_edit.text())
        self.find_next()

    def replace_all(self) -> None:
        needle, replacement = self.find_edit.text(), self.replace_edit.text()
        if not needle:
            return
        text = self.editor.toPlainText()
        self.editor.setPlainText(text.replace(needle, replacement))
        self._refresh_match_count()

    # -- file IO -------------------------------------------------------
    def load(self, path: str) -> None:
        self.path = path
        try:
            size = Path(path).stat().st_size
        except OSError:
            size = 0
        text = Path(path).read_text(encoding="utf-8", errors="replace")
        self.editor.setPlainText(text)
        if self._highlighter is not None:
            self._highlighter.set_path(path if size <= MAX_HIGHLIGHT_BYTES else None)
        self._dirty = False
        self.editor.document().setModified(False)

    def save(self, path: str | None = None) -> str:
        target = path or self.path
        if not target:
            raise ValueError("No path to save")
        Path(target).write_text(self.editor.toPlainText(), encoding="utf-8")
        if self.path != target:
            self.path = target
            if self._highlighter is not None:
                self._highlighter.set_path(target)
        self._dirty = False
        self.editor.document().setModified(False)
        return target

    def reload_from_disk(self) -> bool:
        if not self.path or self._dirty:
            return False
        pos = self.editor.textCursor().position()
        self.load(self.path)
        cursor = self.editor.textCursor()
        cursor.setPosition(min(pos, len(self.editor.toPlainText())))
        self.editor.setTextCursor(cursor)
        return True

    def text(self) -> str:
        return self.editor.toPlainText()

    def set_text(self, text: str) -> None:
        self.editor.setPlainText(text)
        self._dirty = False
        self.editor.document().setModified(False)

    def is_dirty(self) -> bool:
        return self._dirty

    def goto_line(self, line: int, column: int = 1) -> None:
        block = self.editor.document().findBlockByNumber(max(0, line - 1))
        if not block.isValid():
            return
        cursor = QTextCursor(block)
        cursor.movePosition(
            QTextCursor.MoveOperation.Right, QTextCursor.MoveMode.MoveAnchor, max(0, column - 1)
        )
        self.editor.setTextCursor(cursor)
        self.editor.centerCursor()
        self.editor.setFocus()

    # -- settings ------------------------------------------------------
    def set_font(self, family: str, size: int) -> None:
        font = QFont(family, size)
        font.setStyleHint(QFont.StyleHint.Monospace)
        self.editor.setFont(font)
        self.editor.setTabStopDistance(self.tab_width() * self.editor.fontMetrics().horizontalAdvance(" "))
        if self._highlighter is not None:
            self._highlighter.set_font(font)

    def set_tab_width(self, width: int) -> None:
        self.editor.setTabStopDistance(width * self.editor.fontMetrics().horizontalAdvance(" "))

    def tab_width(self) -> int:
        space = max(1, self.editor.fontMetrics().horizontalAdvance(" "))
        return max(1, round(self.editor.tabStopDistance() / space))

    def set_word_wrap(self, enabled: bool) -> None:
        self.editor.setLineWrapMode(
            QPlainTextEdit.LineWrapMode.WidgetWidth if enabled else QPlainTextEdit.LineWrapMode.NoWrap
        )

    # -- signals -------------------------------------------------------
    def _on_changed(self) -> None:
        if not self.editor.document().isModified():
            return
        self._dirty = True
        self.text_changed.emit()

    def _emit_cursor(self) -> None:
        cursor = self.editor.textCursor()
        self.cursor_position_changed.emit(cursor.blockNumber() + 1, cursor.positionInBlock() + 1)

    def selected_or_all_text(self) -> str:
        cursor = self.editor.textCursor()
        if cursor.hasSelection():
            return cursor.selectedText().replace("\u2029", "\n")
        return self.editor.toPlainText()

    def _emit_ai_action(self, action: str) -> None:
        code = self.selected_or_all_text()
        if not code.strip():
            return
        self.ai_action_requested.emit(action, str(self.path or ""), code)
