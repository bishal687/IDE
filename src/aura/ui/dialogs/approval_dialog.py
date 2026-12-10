"""Approval dialog showing a unified diff for file edits."""
from __future__ import annotations

import difflib

from aura.ui.qt import (
    QDialog,
    QDialogButtonBox,
    QHBoxLayout,
    QLabel,
    QPlainTextEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)


def unified_diff(old_text: str, new_text: str, path: str) -> str:
    old_lines = old_text.splitlines(keepends=True)
    new_lines = new_text.splitlines(keepends=True)
    if old_lines and not old_lines[-1].endswith("\n"):
        old_lines[-1] += "\n"
    if new_lines and not new_lines[-1].endswith("\n"):
        new_lines[-1] += "\n"
    return "".join(
        difflib.unified_diff(
            old_lines, new_lines, fromfile=f"a/{path}", tofile=f"b/{path}", lineterm=""
        )
    )


class ApprovalDialog(QDialog):
    def __init__(
        self,
        tool_name: str,
        path: str,
        old_text: str,
        new_text: str,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle(f"Approve {tool_name}")
        self.setMinimumSize(700, 500)
        self._build_ui(tool_name, path)
        self._set_diff(path, old_text, new_text)

    def _build_ui(self, tool_name: str, path: str) -> None:
        layout = QVBoxLayout(self)
        header = QHBoxLayout()
        header.addWidget(QLabel(f"<b>{tool_name}</b> — {path}"))
        header.addStretch()
        layout.addLayout(header)

        self.diff_edit = QPlainTextEdit()
        self.diff_edit.setReadOnly(True)
        self.diff_edit.setStyleSheet(
            "QPlainTextEdit { background:#1e1e1e; color:#d4d4d4; border:none; "
            "font-family:Consolas; font-size:10pt; }"
        )
        layout.addWidget(self.diff_edit)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Yes | QDialogButtonBox.StandardButton.No
        )
        buttons.button(QDialogButtonBox.StandardButton.Yes).setText("Approve")
        buttons.button(QDialogButtonBox.StandardButton.No).setText("Reject")
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)

        self.apply_always = QPushButton("Approve for this session")
        self.apply_always.setCheckable(True)
        self.apply_always.setProperty("secondary", True)
        buttons.addButton(self.apply_always, QDialogButtonBox.ButtonRole.ActionRole)

        layout.addWidget(buttons)

    def _set_diff(self, path: str, old_text: str, new_text: str) -> None:
        if old_text or new_text:
            diff = unified_diff(old_text, new_text, path)
            self.diff_edit.setPlainText(diff if diff else "(empty diff)")
        else:
            self.diff_edit.setPlainText("No preview available.")

    def approved(self) -> bool:
        return self.result() == QDialog.DialogCode.Accepted

    def always_for_session(self) -> bool:
        return self.apply_always.isChecked()
