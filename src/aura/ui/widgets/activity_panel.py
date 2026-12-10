"""Live execution timeline fed by real agent events.

Rows are created only when the agent reports something. There is no timer that
invents progress, and no percentage is shown because the runtime does not
report one.
"""
from __future__ import annotations

import time

from aura.ui.qt import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    Qt,
    QVBoxLayout,
    QWidget,
)
from aura.ui.widgets.primitives import SectionHeader

_STATE_GLYPH = {"run": "◐", "done": "✔", "fail": "✖", "wait": "○", "info": "•"}


class ActivityPanel(QWidget):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._tokens: dict = {}
        self._started_at: float | None = None
        self._rows: list[tuple[QWidget, str]] = []
        self._build_ui()

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        # ── Top bar ───────────────────────────────────────────────────
        from aura.ui.qt import QHBoxLayout, QPushButton
        top = QHBoxLayout()
        top.setContentsMargins(12, 8, 12, 8)
        top.setSpacing(8)
        top.addWidget(SectionHeader("Execution Timeline"))
        clear_btn = QPushButton("Clear")
        clear_btn.setObjectName("compactButton")
        clear_btn.setProperty("secondary", True)
        clear_btn.clicked.connect(self.clear)
        top.addWidget(clear_btn)
        layout.addLayout(top)

        # ── Empty state ───────────────────────────────────────────────
        self.empty = QLabel(
            "No activity yet.\nStart a task in the agent workspace."
        )
        self.empty.setObjectName("emptyState")
        self.empty.setWordWrap(True)
        self.empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(self.empty)

        # ── Scroll area ───────────────────────────────────────────────
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.container = QWidget()
        self.rows = QVBoxLayout(self.container)
        self.rows.setContentsMargins(8, 4, 8, 8)
        self.rows.setSpacing(4)
        self.rows.addStretch(1)
        self.scroll.setWidget(self.container)
        layout.addWidget(self.scroll, 1)
        self.scroll.setVisible(False)

    # -- events --------------------------------------------------------
    def start_task(self, title: str) -> None:
        self.clear()
        self._started_at = time.monotonic()
        self.add(title, "Task submitted", "run")

    def add(self, title: str, detail: str = "", state: str = "run") -> None:
        self.empty.setVisible(False)
        self.scroll.setVisible(True)
        elapsed = ""
        if self._started_at is not None:
            elapsed = f"{int(time.monotonic() - self._started_at)}s"
        row = self._make_row(title, detail, state, elapsed)
        self.rows.insertWidget(self.rows.count() - 1, row)
        self._rows.append((row, state))
        bar = self.scroll.verticalScrollBar()
        bar.setValue(bar.maximum())

    def mark_last(self, state: str, detail: str = "") -> None:
        if not self._rows:
            return
        row, _ = self._rows[-1]
        label = row.findChild(QLabel, "activityDetail")
        if label is not None and detail:
            label.setText(detail)
        glyph = row.findChild(QLabel, "activityGlyph")
        if glyph is not None:
            glyph.setText(_STATE_GLYPH.get(state, "•"))
            if self._tokens:
                glyph.setStyleSheet(f"color:{self._color_for(state)};")
        self._rows[-1] = (row, state)

    def clear(self) -> None:
        while self.rows.count() > 1:
            item = self.rows.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()
        self._rows.clear()
        self._started_at = None
        self.empty.setVisible(True)
        self.scroll.setVisible(False)

    # -- rendering -----------------------------------------------------
    def _make_row(self, title: str, detail: str, state: str, elapsed: str) -> QWidget:
        row = QFrame()
        row.setObjectName("activityRow")
        row.setProperty("state", state)
        layout = QHBoxLayout(row)
        layout.setContentsMargins(10, 8, 10, 8)
        layout.setSpacing(10)

        glyph = QLabel(_STATE_GLYPH.get(state, "•"))
        glyph.setObjectName("activityGlyph")
        glyph.setFixedWidth(16)
        glyph.setAlignment(Qt.AlignmentFlag.AlignCenter)
        if self._tokens:
            glyph.setStyleSheet(f"color:{self._color_for(state)}; font-size:10pt;")
        layout.addWidget(glyph)

        text_col = QVBoxLayout()
        text_col.setSpacing(2)
        name = QLabel(title)
        name.setObjectName("activityTitle")
        name.setWordWrap(True)
        text_col.addWidget(name)
        detail_label = QLabel(detail)
        detail_label.setObjectName("activityDetail")
        detail_label.setWordWrap(True)
        detail_label.setVisible(bool(detail))
        text_col.addWidget(detail_label)
        layout.addLayout(text_col, 1)

        if elapsed:
            stamp = QLabel(elapsed)
            stamp.setObjectName("activityTime")
            layout.addWidget(stamp)
        return row

    def _color_for(self, state: str) -> str:
        if state == "done":
            return self._tokens.get("success", "#4eba7a")
        if state == "fail":
            return self._tokens.get("error", "#e06c6c")
        if state == "run":
            return self._tokens.get("accent", "#4c8dff")
        return self._tokens.get("text_muted", "#8b939b")

    def apply_theme(self, tokens: dict) -> None:
        self._tokens = tokens
        for row, state in self._rows:
            glyph = row.findChild(QLabel, "activityGlyph")
            if glyph is not None:
                glyph.setStyleSheet(f"color:{self._color_for(state)};")
