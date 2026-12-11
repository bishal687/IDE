"""Approval dialog showing a unified diff for file edits."""
from __future__ import annotations

import difflib

from aura.ui.qt import (
    QDialog,
    QDialogButtonBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
    QWidget,
)
from aura.ui.theme.tokens import DARK as DEFAULT_TOKENS
from aura.ui.widgets.diff_view import DiffView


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
        self.setMinimumSize(720, 520)
        self._build_ui(tool_name, path)
        self._set_diff(path, old_text, new_text)

    def _build_ui(self, tool_name: str, path: str) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        header = QFrame()
        header.setObjectName("dialogHeader")
        header_layout = QHBoxLayout(header)
        header_layout.setContentsMargins(18, 14, 18, 14)
        header_layout.setSpacing(10)
        icon = QLabel("⚠")
        icon.setObjectName("approvalIcon")
        header_layout.addWidget(icon)
        title_col = QVBoxLayout()
        title_col.setSpacing(2)
        title = QLabel(f"Approve {tool_name}")
        title.setObjectName("dialogTitle")
        subtitle = QLabel(path or "Proposed file change")
        subtitle.setObjectName("mutedLabel")
        title_col.addWidget(title)
        title_col.addWidget(subtitle)
        header_layout.addLayout(title_col, 1)
        layout.addWidget(header)

        body = QWidget()
        body_layout = QVBoxLayout(body)
        body_layout.setContentsMargins(18, 14, 18, 16)
        body_layout.setSpacing(12)

        self.diff_edit = DiffView()
        self.diff_edit.setMaximumHeight(16777215)
        self.diff_edit.setVisible(True)
        self.diff_edit.apply_theme(DEFAULT_TOKENS)
        body_layout.addWidget(self.diff_edit, 1)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Yes | QDialogButtonBox.StandardButton.No
        )
        approve_btn = buttons.button(QDialogButtonBox.StandardButton.Yes)
        approve_btn.setText("Approve")
        approve_btn.setProperty("primary", True)
        reject_btn = buttons.button(QDialogButtonBox.StandardButton.No)
        reject_btn.setText("Reject")
        reject_btn.setProperty("danger", True)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)

        self.apply_always = QPushButton("Approve for this session")
        self.apply_always.setCheckable(True)
        self.apply_always.setProperty("secondary", True)
        buttons.addButton(self.apply_always, QDialogButtonBox.ButtonRole.ActionRole)

        body_layout.addWidget(buttons)
        layout.addWidget(body, 1)

    def _set_diff(self, path: str, old_text: str, new_text: str) -> None:
        if old_text or new_text:
            self.diff_edit.set_diff(old_text, new_text)
        else:
            self.diff_edit.setPlainText("No preview available.")

    def approved(self) -> bool:
        return self.result() == QDialog.DialogCode.Accepted

    def always_for_session(self) -> bool:
        return self.apply_always.isChecked()
