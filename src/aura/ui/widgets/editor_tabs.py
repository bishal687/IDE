"""Multi-tab editor container."""
from __future__ import annotations

from pathlib import Path

from aura.ui.qt import QFileDialog, QMessageBox, Qt, QTabWidget, QWidget, Signal
from aura.ui.theme.tokens import DARK as DEFAULT_TOKENS
from aura.ui.widgets.code_editor import CodeEditor


class EditorTabs(QTabWidget):
    current_file_changed = Signal(str)
    cursor_position_changed = Signal(int, int)
    file_saved = Signal(str)
    file_closed = Signal(str)
    ai_action_requested = Signal(str, str, str)  # action, file_path, code

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("editorTabs")
        self._tokens = DEFAULT_TOKENS
        self._editor_preferences = ("JetBrains Mono", 11, 4, False)
        self.setTabsClosable(True)
        self.setMovable(True)
        self.setDocumentMode(True)
        self.setElideMode(Qt.TextElideMode.ElideMiddle)
        self.tabCloseRequested.connect(self.close_tab)
        self.currentChanged.connect(self._on_current_changed)

    def set_theme(self, tokens: dict) -> None:
        """Apply a theme to all open editors and to editors opened later."""
        self._tokens = tokens
        for editor in self._editors():
            editor.apply_theme(tokens)

    def set_preferences(self, font_family: str, font_size: int, tab_width: int, word_wrap: bool) -> None:
        self._editor_preferences = (font_family, font_size, tab_width, word_wrap)
        for editor in self._editors():
            self._apply_preferences(editor)

    # -- open / create -------------------------------------------------
    def open_file(self, path: str, line: int | None = None) -> CodeEditor:
        normalized = str(Path(path).resolve())
        for i in range(self.count()):
            editor = self.widget(i)
            if isinstance(editor, CodeEditor) and editor.path and str(Path(editor.path).resolve()) == normalized:
                self.setCurrentIndex(i)
                if line:
                    editor.goto_line(line)
                return editor
        editor = CodeEditor(normalized, self, tokens=self._tokens)
        self._apply_preferences(editor)
        self._wire_editor(editor)
        index = self.addTab(editor, Path(normalized).name)
        self.setCurrentIndex(index)
        self.setTabToolTip(index, normalized)
        self.current_file_changed.emit(normalized)
        if line:
            editor.goto_line(line)
        return editor

    def new_untitled(self) -> CodeEditor:
        editor = CodeEditor(None, self, tokens=self._tokens)
        self._apply_preferences(editor)
        self._wire_editor(editor)
        index = self.addTab(editor, "Untitled")
        self.setCurrentIndex(index)
        return editor

    def _wire_editor(self, editor: CodeEditor) -> None:
        editor.text_changed.connect(lambda e=editor: self._update_tab_title(e))
        editor.cursor_position_changed.connect(self.cursor_position_changed.emit)
        editor.ai_action_requested.connect(self.ai_action_requested.emit)

    def _apply_preferences(self, editor: CodeEditor) -> None:
        family, size, tab_width, word_wrap = self._editor_preferences
        editor.set_font(family, size)
        editor.set_tab_width(tab_width)
        editor.set_word_wrap(word_wrap)

    # -- lookup --------------------------------------------------------
    def current_editor(self) -> CodeEditor | None:
        widget = self.currentWidget()
        return widget if isinstance(widget, CodeEditor) else None

    def editor_for_path(self, path: str) -> CodeEditor | None:
        target = str(Path(path).resolve())
        for i in range(self.count()):
            editor = self.widget(i)
            if isinstance(editor, CodeEditor) and editor.path and str(Path(editor.path).resolve()) == target:
                return editor
        return None

    def open_paths(self) -> list[str]:
        return [e.path for e in self._editors() if e.path]

    def _editors(self) -> list[CodeEditor]:
        return [self.widget(i) for i in range(self.count()) if isinstance(self.widget(i), CodeEditor)]

    # -- close / save --------------------------------------------------
    def close_tab(self, index: int) -> None:
        editor = self.widget(index)
        if not isinstance(editor, CodeEditor):
            return
        if editor.is_dirty():
            name = Path(editor.path).name if editor.path else "Untitled"
            res = QMessageBox.question(
                self,
                "Unsaved Changes",
                f"Save changes to {name}?",
                QMessageBox.StandardButton.Save
                | QMessageBox.StandardButton.Discard
                | QMessageBox.StandardButton.Cancel,
            )
            if res == QMessageBox.StandardButton.Cancel:
                return
            if res == QMessageBox.StandardButton.Save and not self.save_editor(editor):
                return
        path = editor.path
        self.removeTab(index)
        editor.deleteLater()
        if path:
            self.file_closed.emit(path)

    def close_all(self) -> bool:
        for i in reversed(range(self.count())):
            before = self.count()
            self.close_tab(i)
            if self.count() == before:
                return False  # user cancelled
        return True

    def save_editor(self, editor: CodeEditor | None = None) -> bool:
        editor = editor or self.current_editor()
        if editor is None:
            return False
        if not editor.path:
            return self.save_editor_as(editor)
        try:
            path = editor.save()
        except OSError as exc:
            QMessageBox.critical(self, "Save Failed", str(exc))
            return False
        self._update_tab_title(editor)
        self.file_saved.emit(path)
        return True

    def save_editor_as(self, editor: CodeEditor | None = None) -> bool:
        editor = editor or self.current_editor()
        if editor is None:
            return False
        start = editor.path or str(Path.home())
        path, _ = QFileDialog.getSaveFileName(self, "Save File As", start)
        if not path:
            return False
        try:
            saved = editor.save(path)
        except OSError as exc:
            QMessageBox.critical(self, "Save Failed", str(exc))
            return False
        self._update_tab_title(editor)
        self.file_saved.emit(saved)
        return True

    def save_all(self) -> None:
        for editor in self._editors():
            if editor.is_dirty():
                self.save_editor(editor)

    def any_dirty(self) -> bool:
        return any(e.is_dirty() for e in self._editors())

    # -- external changes ----------------------------------------------
    def handle_external_change(self, path: str) -> None:
        """Reload a tab if the file changed on disk and the buffer is clean."""
        editor = self.editor_for_path(path)
        if editor is not None:
            editor.reload_from_disk()

    def handle_external_delete(self, path: str) -> None:
        editor = self.editor_for_path(path)
        if editor is None:
            return
        if editor.is_dirty():
            res = QMessageBox.question(
                self,
                "File Deleted",
                f"{Path(path).name} was deleted outside the editor. Close its unsaved tab?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            )
            if res != QMessageBox.StandardButton.Yes:
                return
        index = self.indexOf(editor)
        self.removeTab(index)
        editor.deleteLater()

    # -- internals -----------------------------------------------------
    def _update_tab_title(self, editor: CodeEditor) -> None:
        index = self.indexOf(editor)
        if index < 0:
            return
        name = Path(editor.path).name if editor.path else "Untitled"
        if editor.is_dirty():
            name = f"● {name}"
        self.setTabText(index, name)
        if editor.path:
            self.setTabToolTip(index, editor.path)

    def _on_current_changed(self, index: int) -> None:
        editor = self.widget(index)
        if isinstance(editor, CodeEditor):
            if editor.path:
                self.current_file_changed.emit(editor.path)
            cursor = editor.editor.textCursor()
            self.cursor_position_changed.emit(cursor.blockNumber() + 1, cursor.positionInBlock() + 1)
