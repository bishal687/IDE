"""Preview workspace.

This build has no embedded browser: the installed PySide6 has no
``QtWebEngineWidgets``. The panel says so plainly and still offers the two real
actions it can do: re-check the runtime, and open a URL in your own browser.
"""
from __future__ import annotations

from aura.ui.qt import (
    QDesktopServices,
    QFrame,
    QHBoxLayout,
    QLineEdit,
    QPushButton,
    QUrl,
    QVBoxLayout,
    QWidget,
)
from aura.ui.widgets.primitives import EmptyState, SectionHeader


class PreviewPanel(QWidget):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._build_ui()
        self.check_runtime()

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        toolbar = QWidget()
        toolbar.setObjectName("panelToolbar")
        tb = QHBoxLayout(toolbar)
        tb.setContentsMargins(12, 8, 12, 8)
        tb.setSpacing(8)
        tb.addWidget(SectionHeader("Web Preview"))
        tb.addStretch(1)
        check_btn = QPushButton("Check runtime")
        check_btn.setObjectName("compactButton")
        check_btn.setProperty("secondary", True)
        check_btn.clicked.connect(self.check_runtime)
        tb.addWidget(check_btn)
        layout.addWidget(toolbar)

        body = QWidget()
        body_layout = QVBoxLayout(body)
        body_layout.setContentsMargins(14, 14, 14, 14)
        body_layout.setSpacing(12)

        self.state = EmptyState("")
        body_layout.addWidget(self.state)

        card = QFrame()
        card.setObjectName("panelCard")
        card_layout = QHBoxLayout(card)
        card_layout.setContentsMargins(12, 12, 12, 12)
        card_layout.setSpacing(8)
        self.url_edit = QLineEdit()
        self.url_edit.setObjectName("searchBar")
        self.url_edit.setPlaceholderText("http://127.0.0.1:5173")
        self.url_edit.returnPressed.connect(self.open_external)
        card_layout.addWidget(self.url_edit, 1)
        open_btn = QPushButton("Open in browser")
        open_btn.setProperty("primary", True)
        open_btn.clicked.connect(self.open_external)
        card_layout.addWidget(open_btn)
        body_layout.addWidget(card)

        body_layout.addStretch(1)
        layout.addWidget(body, 1)

    def check_runtime(self) -> None:
        try:
            from PySide6 import QtWebEngineWidgets  # noqa: F401

            self.state.set_text(
                "Qt WebEngine is importable. An embedded preview view is not wired in "
                "this build yet, so pages still open in your browser."
            )
        except Exception:
            self.state.set_text(
                "Embedded preview is unavailable: this PySide6 install has no "
                "QtWebEngineWidgets, so no page can be rendered inside KALI.\n\n"
                "Run your dev server yourself (for example `npm run dev`) and open its "
                "URL below, or install a Qt WebEngine build and wire a preview view."
            )

    def open_external(self) -> None:
        url = self.url_edit.text().strip()
        if not url:
            return
        if "://" not in url:
            url = f"http://{url}"
        QDesktopServices.openUrl(QUrl(url))
