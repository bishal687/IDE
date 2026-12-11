"""Application header: identity, project, search, status and quick actions.

Mimics the compact top bar of modern AI IDEs. Every control is wired to a real
action; nothing here is decorative except the brand mark.
"""
from __future__ import annotations

from aura.branding import APP_NAME, APP_TAGLINE, APP_TAGLINE_CYBER
from aura.core.permissions import MODE_LABELS, MODES, describe
from aura.ui.qt import (
    QActionGroup,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMenu,
    Qt,
    QToolButton,
    QWidget,
    Signal,
)
from aura.ui.theme.tokens import PANEL


class _SearchField(QLineEdit):
    """Read-only search affordance that opens the command palette on click."""

    clicked = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setReadOnly(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def mousePressEvent(self, event) -> None:  # noqa: N802
        self.clicked.emit()
        super().mousePressEvent(event)


class HeaderBar(QFrame):
    search_requested = Signal()
    palette_requested = Signal()
    settings_requested = Signal()
    theme_requested = Signal()
    open_folder_requested = Signal()
    project_selected = Signal(str)
    model_requested = Signal()
    permission_mode_changed = Signal(str)
    sidebar_toggled = Signal()
    provider_health_requested = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("appHeader")
        self.setFixedHeight(PANEL["toolbar"])
        self._build_ui()

    def _build_ui(self) -> None:
        layout = QHBoxLayout(self)
        layout.setContentsMargins(10, 0, 10, 0)
        layout.setSpacing(6)

        self.sidebar_btn = QToolButton()
        self.sidebar_btn.setText("◧")
        self.sidebar_btn.setToolTip("Toggle context sidebar (Ctrl+B)")
        self.sidebar_btn.setObjectName("headerIcon")
        self.sidebar_btn.clicked.connect(self.sidebar_toggled.emit)
        layout.addWidget(self.sidebar_btn)

        logo = QLabel("K")
        logo.setObjectName("brandMark")
        layout.addWidget(logo)
        word = QLabel(APP_NAME)
        word.setObjectName("brandWord")
        word.setToolTip(APP_TAGLINE)
        layout.addWidget(word)

        layout.addSpacing(4)

        self.project_btn = QToolButton()
        self.project_btn.setObjectName("headerPill")
        self.project_btn.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        self.project_btn.setToolTip("Switch project")
        self.project_btn.setText("No project  ▾")
        self.project_menu = QMenu(self.project_btn)
        self.project_btn.setMenu(self.project_menu)
        layout.addWidget(self.project_btn)

        self.search_btn = _SearchField()
        self.search_btn.setObjectName("searchBar")
        self.search_btn.setPlaceholderText("⌕  Search files, commands…  (Ctrl+Shift+P)")
        self.search_btn.setMinimumWidth(240)
        self.search_btn.setMaximumWidth(480)
        self.search_btn.clicked.connect(self.palette_requested.emit)
        layout.addWidget(self.search_btn, 1)

        layout.addStretch(1)

        self.status_chip = QLabel("Ready")
        self.status_chip.setObjectName("chip")
        self.status_chip.setProperty("state", "idle")
        self.status_chip.setToolTip("Agent status")
        layout.addWidget(self.status_chip)

        self.mode_btn = QToolButton()
        self.mode_btn.setObjectName("headerPill")
        self.mode_btn.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        self.mode_btn.setToolTip("Agent permission mode")
        self.mode_menu = QMenu(self.mode_btn)
        self._mode_group = QActionGroup(self)
        self._mode_group.setExclusive(True)
        self._mode_actions = {}
        for key in MODES:
            action = self.mode_menu.addAction(f"{MODE_LABELS[key]} Mode")
            action.setCheckable(True)
            self._mode_group.addAction(action)
            action.setToolTip(describe(key))
            action.triggered.connect(lambda _checked=False, m=key: self.permission_mode_changed.emit(m))
            self._mode_actions[key] = action
        self.mode_btn.setMenu(self.mode_menu)
        layout.addWidget(self.mode_btn)
        self.set_permission_mode("trusted")

        self.model_chip = QLabel("no model")
        self.model_chip.setObjectName("chip")
        self.model_chip.setToolTip("Active provider and model (click to configure)")
        self.model_chip.setCursor(Qt.CursorShape.PointingHandCursor)
        self.model_chip.mousePressEvent = lambda _e: self.model_requested.emit()
        layout.addWidget(self.model_chip)

        self.health_chip = QLabel("●")
        self.health_chip.setObjectName("healthChip")
        self.health_chip.setToolTip("Provider connection (click to re-check)")
        self.health_chip.setFixedWidth(18)
        self.health_chip.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.health_chip.setCursor(Qt.CursorShape.PointingHandCursor)
        self.health_chip.mousePressEvent = lambda _e: self.provider_health_requested.emit()
        layout.addWidget(self.health_chip)

        self.theme_btn = QToolButton()
        self.theme_btn.setText("◐")
        self.theme_btn.setToolTip("Cycle theme (Dark / Cyber / Light / System)")
        self.theme_btn.setObjectName("headerIcon")
        self.theme_btn.clicked.connect(self.theme_requested.emit)
        layout.addWidget(self.theme_btn)

        self.settings_btn = QToolButton()
        self.settings_btn.setText("⚙")
        self.settings_btn.setToolTip("Settings")
        self.settings_btn.setObjectName("headerIcon")
        self.settings_btn.clicked.connect(self.settings_requested.emit)
        layout.addWidget(self.settings_btn)

    # -- state ---------------------------------------------------------
    def set_project(self, name: str, recents: list[str] | None = None) -> None:
        label = name or "No project"
        self.project_btn.setText(f"{label}  ▾")
        self.project_menu.clear()
        self.project_menu.addAction("Open Folder…", self.open_folder_requested.emit)
        recents = recents or []
        if recents:
            self.project_menu.addSeparator()
            for path in recents[:8]:
                action = self.project_menu.addAction(path)
                action.triggered.connect(lambda _checked, p=path: self.project_selected.emit(p))

    def set_model(self, text: str) -> None:
        self.model_chip.setText(text)

    def set_provider_health(self, healthy: bool, detail: str = "") -> None:
        """Update the provider health indicator."""
        if healthy:
            self.health_chip.setText("●")
            self.health_chip.setProperty("state", "healthy")
            self.health_chip.setToolTip(f"Provider connected: {detail or 'OK'}")
        else:
            self.health_chip.setText("●")
            self.health_chip.setProperty("state", "unhealthy")
            self.health_chip.setToolTip(f"Provider unreachable: {detail or 'Check connection'}")
        self.health_chip.style().unpolish(self.health_chip)
        self.health_chip.style().polish(self.health_chip)

    def set_provider_health_checking(self) -> None:
        self.health_chip.setText("◌")
        self.health_chip.setProperty("state", "checking")
        self.health_chip.setToolTip("Checking provider connection...")
        self.health_chip.style().unpolish(self.health_chip)
        self.health_chip.style().polish(self.health_chip)

    def set_permission_mode(self, mode: str) -> None:
        if mode not in self._mode_actions:
            mode = "supervised"
        self._mode_actions[mode].setChecked(True)
        self.mode_btn.setText(f"{MODE_LABELS[mode]} Mode  ▾")
        self.mode_btn.setToolTip(describe(mode))

    def set_agent_status(self, text: str) -> None:
        raw = (text or "Ready").strip()
        lower = raw.lower()
        state = "idle"
        short = raw
        if "error" in lower or "failed" in lower or "unavailable" in lower:
            state = "fail"
            if ";" in raw:
                short = raw.split(";", 1)[0].strip()
        elif "approval" in lower or "waiting" in lower:
            state = "warn"
        elif any(
            k in lower
            for k in ("running", "thinking", "checking", "starting", "cancelling", "resuming", "tool:")
        ):
            state = "busy"
        elif "completed" in lower or "kilo ready" in lower or "acp v1" in lower:
            state = "done"
        if len(short) > 28:
            short = short[:25].rstrip() + "…"
        self.status_chip.setText(short)
        self.status_chip.setToolTip(raw)
        self.status_chip.setProperty("state", state)
        self.status_chip.style().unpolish(self.status_chip)
        self.status_chip.style().polish(self.status_chip)

    def set_theme(self, theme: str) -> None:
        """Update tagline based on theme."""
        word = self.findChild(QLabel, "brandWord")
        if word:
            if theme == "cyber":
                word.setToolTip(APP_TAGLINE_CYBER)
            else:
                word.setToolTip(APP_TAGLINE)
