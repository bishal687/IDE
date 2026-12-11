"""Preview workspace.

Provides an interactive native 3D Isometric Spatial Architecture map alongside
a Web Preview launcher (opening URLs externally when QtWebEngine is absent).
"""
from __future__ import annotations

from pathlib import Path
from typing import Any

from aura.ui.qt import (
    QDesktopServices,
    QFrame,
    QHBoxLayout,
    QLineEdit,
    QPushButton,
    QStackedWidget,
    QUrl,
    QVBoxLayout,
    QWidget,
    Signal,
)
from aura.ui.widgets.primitives import EmptyState, SectionHeader
from aura.ui.widgets.spatial_map import SpatialArchitectureWidget


class PreviewPanel(QWidget):
    file_open_requested = Signal(str)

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
        tb.setSpacing(6)
        tb.addWidget(SectionHeader("3D & Preview"))
        tb.addStretch(1)

        self.btn_spatial = QPushButton("3D Map")
        self.btn_spatial.setObjectName("compactButton")
        self.btn_spatial.setCheckable(True)
        self.btn_spatial.setChecked(True)
        self.btn_spatial.clicked.connect(lambda: self._switch_mode(0))
        tb.addWidget(self.btn_spatial)

        self.btn_web = QPushButton("Web Preview")
        self.btn_web.setObjectName("compactButton")
        self.btn_web.setCheckable(True)
        self.btn_web.clicked.connect(lambda: self._switch_mode(1))
        tb.addWidget(self.btn_web)

        check_btn = QPushButton("Check runtime")
        check_btn.setObjectName("compactButton")
        check_btn.setProperty("secondary", True)
        check_btn.clicked.connect(self.check_runtime)
        tb.addWidget(check_btn)
        layout.addWidget(toolbar)

        self.stack = QStackedWidget()
        self.spatial_map = SpatialArchitectureWidget(self)
        self.spatial_map.file_open_requested.connect(self.file_open_requested.emit)
        self.stack.addWidget(self.spatial_map)

        web_body = QWidget()
        body_layout = QVBoxLayout(web_body)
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
        self.url_edit.setPlaceholderText("http://127.0.0.1:3000")
        self.url_edit.returnPressed.connect(self.open_external)
        card_layout.addWidget(self.url_edit, 1)
        open_btn = QPushButton("Open in browser")
        open_btn.setProperty("primary", True)
        open_btn.clicked.connect(self.open_external)
        card_layout.addWidget(open_btn)
        body_layout.addWidget(card)

        body_layout.addStretch(1)
        self.stack.addWidget(web_body)
        layout.addWidget(self.stack, 1)

    def _switch_mode(self, index: int) -> None:
        self.stack.setCurrentIndex(index)
        self.btn_spatial.setChecked(index == 0)
        self.btn_web.setChecked(index == 1)

    def apply_theme(self, tokens: dict[str, Any]) -> None:
        self.spatial_map.apply_theme(tokens)

    def set_workspace(
        self,
        workspace_root: str | Path | None,
        *,
        git_modified_paths: set[str] | None = None,
        model_text: str = "",
    ) -> None:
        self.spatial_map.set_workspace(
            workspace_root,
            git_modified_paths=git_modified_paths,
            model_text=model_text,
        )

    def check_runtime(self) -> None:
        try:
            from PySide6 import QtWebEngineWidgets  # noqa: F401

            self.state.set_text(
                "Qt WebEngine is importable. An embedded preview view is not wired in "
                "this build yet, so pages still open in your browser."
            )
        except Exception:
            self.state.set_text(
                "Embedded browser preview is unavailable in this PySide6 install "
                "(no QtWebEngineWidgets).\n\n"
                "Use the 3D Map tab for native workspace visualization, or run your web "
                "server (`npm run dev` on port 3000) and open its URL below."
            )

    def open_external(self) -> None:
        url = self.url_edit.text().strip()
        if not url:
            return
        if "://" not in url:
            url = f"http://{url}"
        QDesktopServices.openUrl(QUrl(url))
