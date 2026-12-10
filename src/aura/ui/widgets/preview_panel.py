"""Preview workspace.

This build has no embedded browser: the installed PySide6 has no
``QtWebEngineWidgets``. The panel says so plainly and still offers the two real
actions it can do: re-check the runtime, and open a URL in your own browser.
"""
from __future__ import annotations

from aura.ui.qt import (
    QDesktopServices,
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
        layout.setContentsMargins(10, 8, 10, 8)
        layout.setSpacing(8)

        layout.addWidget(SectionHeader("Web preview"))

        self.state = EmptyState("")
        layout.addWidget(self.state)

        row = QHBoxLayout()
        self.url_edit = QLineEdit()
        self.url_edit.setPlaceholderText("http://127.0.0.1:5173")
        row.addWidget(self.url_edit, 1)
        open_btn = QPushButton("Open in browser")
        open_btn.clicked.connect(self.open_external)
        row.addWidget(open_btn)
        layout.addLayout(row)

        actions = QHBoxLayout()
        check_btn = QPushButton("Check runtime")
        check_btn.setProperty("secondary", True)
        check_btn.clicked.connect(self.check_runtime)
        actions.addWidget(check_btn)
        actions.addStretch()
        layout.addLayout(actions)
        layout.addStretch(1)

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
