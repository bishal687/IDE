"""KALI application bootstrap."""
from __future__ import annotations

import sys

from aura.branding import APP_DISPLAY_NAME, APP_NAME
from aura.core.env import load_dotenv
from aura.core.state import AppState
from aura.ui.main_window import MainWindow
from aura.ui.qt import QApplication, QIcon
from aura.ui.theme.tokens import build_qss, resolve_theme


def app_icon() -> QIcon:
    """Load the KALI mark if the Qt SVG plugin is available; else no icon."""
    from pathlib import Path

    svg = Path(__file__).resolve().parent / "ui" / "assets" / "kali.svg"
    if svg.is_file():
        icon = QIcon(str(svg))
        if not icon.isNull():
            return icon
    return QIcon()


def main() -> int:
    # Optional local overrides. Missing .env is fine: defaults are local.
    load_dotenv()

    app = QApplication.instance() or QApplication(sys.argv)
    app.setApplicationName(APP_DISPLAY_NAME)
    app.setApplicationDisplayName(APP_DISPLAY_NAME)
    app.setOrganizationName(APP_NAME)
    app.setDesktopFileName("kali-ide")

    state = AppState()
    state.initialize()
    app.setStyleSheet(build_qss(resolve_theme(state.config_service.config.theme)))
    icon = app_icon()
    if not icon.isNull():
        app.setWindowIcon(icon)

    window = MainWindow(state)
    window.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
