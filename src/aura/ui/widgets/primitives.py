"""Small shared UI primitives for the KALI shell.

These wrap existing Qt widgets so workspaces share one look and one API instead
of repeating labels, badges and empty-state markup.
"""
from __future__ import annotations

from aura.ui.qt import QFrame, QHBoxLayout, QLabel, QPushButton, Qt, QVBoxLayout, QWidget


class SectionHeader(QWidget):
    """Small uppercase panel title with an optional action button."""

    def __init__(
        self,
        title: str,
        action_text: str = "",
        action=None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(6)
        self.label = QLabel(title.upper())
        self.label.setObjectName("panelTitle")
        layout.addWidget(self.label)
        layout.addStretch(1)
        self.action_button: QPushButton | None = None
        if action_text and action is not None:
            self.action_button = QPushButton(action_text)
            self.action_button.setObjectName("compactButton")
            self.action_button.setProperty("secondary", True)
            self.action_button.clicked.connect(action)
            layout.addWidget(self.action_button)

    def set_title(self, text: str) -> None:
        self.label.setText(text.upper())


class StatusBadge(QLabel):
    """Rounded status chip. States: idle, busy, done, fail, warn."""

    _STATES = {"idle", "busy", "done", "fail", "warn"}

    def __init__(self, text: str = "", state: str = "idle", parent: QWidget | None = None) -> None:
        super().__init__(text, parent)
        self.setObjectName("chip")
        self.set_state(state)

    def set_state(self, state: str) -> None:
        if state not in self._STATES:
            state = "idle"
        self.setProperty("state", state)
        style = self.style()
        style.unpolish(self)
        style.polish(self)


class EmptyState(QFrame):
    """Neutral placeholder card with a short explanation and optional action."""

    def __init__(
        self,
        text: str,
        action_text: str = "",
        action=None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("emptyStateCard")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(10)
        self.label = QLabel(text)
        self.label.setObjectName("emptyState")
        self.label.setWordWrap(True)
        self.label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(self.label)
        self.action_button: QPushButton | None = None
        if action_text and action is not None:
            self.action_button = QPushButton(action_text)
            self.action_button.setObjectName("compactButton")
            self.action_button.setProperty("secondary", True)
            self.action_button.clicked.connect(action)
            layout.addWidget(self.action_button, 0, Qt.AlignmentFlag.AlignCenter)
        layout.addStretch(1)

    def set_text(self, text: str) -> None:
        self.label.setText(text)
