"""Inline diff view used by agent approvals and change review."""
from __future__ import annotations

import difflib

from aura.ui.qt import QColor, QFont, QTextCharFormat, QTextEdit, QWidget


def diff_lines(old: str, new: str, context: int = 3, max_lines: int = 200) -> list[tuple[str, str]]:
    """Return (kind, text) pairs. Kind is add, del, hunk, same or note."""
    old_lines = old.splitlines()
    new_lines = new.splitlines()
    raw = list(difflib.unified_diff(old_lines, new_lines, lineterm="", n=context))
    out: list[tuple[str, str]] = []
    for line in raw[2:]:  # skip --- and +++ headers
        if line.startswith("@@"):
            out.append(("hunk", line))
        elif line.startswith("+"):
            out.append(("add", line[1:]))
        elif line.startswith("-"):
            out.append(("del", line[1:]))
        elif line.startswith(" "):
            out.append(("same", line[1:]))
        else:
            out.append(("same", line))
    if len(out) > max_lines:
        hidden = len(out) - max_lines
        out = out[:max_lines]
        out.append(("note", f"… {hidden} more diff lines not shown"))
    if not out and old != new:
        out = [("note", "No line diff available for this change.")]
    if not out:
        out = [("note", "This change leaves the text the same.")]
    return out


class DiffView(QTextEdit):
    """Read-only, colour-coded unified diff. Hidden when there is no diff."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("diffView")
        self.setReadOnly(True)
        self.setLineWrapMode(QTextEdit.LineWrapMode.NoWrap)
        font = QFont("JetBrains Mono", 9)
        font.setStyleHint(QFont.StyleHint.Monospace)
        self.setFont(font)
        self.setMaximumHeight(190)
        self.setVisible(False)
        self._tokens: dict = {}

    def apply_theme(self, tokens: dict) -> None:
        self._tokens = tokens
        self.setStyleSheet(
            f"QTextEdit {{ background:{tokens['editor_bg']}; color:{tokens['text']}; "
            f"border:1px solid {tokens['border']}; border-radius:8px; padding:10px; }}"
        )
        if getattr(self, "_last", None) is not None:
            self._paint(self._last)

    def set_diff(self, old: str, new: str) -> None:
        self._last = (old, new)
        self.clear()
        self._paint(self._last)
        self.setVisible(True)

    def _paint(self, pair: tuple[str, str]) -> None:
        old, new = pair
        cursor = self.textCursor()
        for kind, text in diff_lines(old, new):
            fmt = QTextCharFormat()
            if self._tokens:
                color = {
                    "add": self._tokens.get("success", "#27C978"),
                    "del": self._tokens.get("error", "#F06464"),
                    "hunk": self._tokens.get("accent_soft", "#5798FF"),
                    "same": self._tokens.get("text_muted", "#A3ADBD"),
                    "note": self._tokens.get("text_faint", "#687487"),
                }.get(kind, self._tokens.get("text", "#F4F6FA"))
                fmt.setForeground(QColor(color))
            cursor.insertText(self._prefix(kind) + text + "\n", fmt)
        self.moveCursor(QTextEdit.CursorMoveOperation.Start)
        self.setVisible(True)

    def _prefix(self, kind: str) -> str:
        return {"add": "+", "del": "-", "hunk": "", "same": " ", "note": ""}.get(kind, " ")

    def text_lines(self) -> list[str]:
        return self.toPlainText().splitlines()
