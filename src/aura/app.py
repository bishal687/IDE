"""KALI application bootstrap."""
from __future__ import annotations

import sys
import traceback
from pathlib import Path

from aura.branding import APP_DISPLAY_NAME, APP_NAME
from aura.core.env import load_dotenv
from aura.core.state import AppState
from aura.ui.main_window import MainWindow
from aura.ui.qt import QApplication, QIcon
from aura.ui.theme.tokens import build_qss, resolve_theme


def app_icon() -> QIcon:
    """Load the KALI mark if the Qt SVG plugin is available; else no icon."""
    svg = Path(__file__).resolve().parent / "ui" / "assets" / "kali.svg"
    if svg.is_file():
        icon = QIcon(str(svg))
        if not icon.isNull():
            return icon
    return QIcon()


def crash_log_path() -> Path:
    """Where unhandled UI errors are recorded."""
    from aura.core.config import data_dir

    path = data_dir() / "crash.log"
    path.parent.mkdir(parents=True, exist_ok=True)
    return path


def _write_crash(detail: str) -> None:
    try:
        with crash_log_path().open("a", encoding="utf-8") as handle:
            handle.write(detail + "\n")
    except OSError:
        pass


def _install_excepthook(app: QApplication) -> None:
    """Record unhandled exceptions instead of losing them with a console traceback."""
    previous = sys.excepthook

    def handler(exc_type, exc, tb) -> None:
        _write_crash("".join(traceback.format_exception(exc_type, exc, tb)))
        previous(exc_type, exc, tb)
        from aura.ui.qt import QMessageBox

        QMessageBox.critical(
            None,
            "KALI IDE",
            f"{exc_type.__name__}: {exc}\n\nDetails were written to the crash log.",
        )

    sys.excepthook = handler


def main() -> int:
    # Optional local overrides. Missing .env is fine: defaults are local.
    load_dotenv()

    app = QApplication.instance() or QApplication(sys.argv)
    app.setApplicationName(APP_DISPLAY_NAME)
    app.setApplicationDisplayName(APP_DISPLAY_NAME)
    app.setOrganizationName(APP_NAME)
    app.setDesktopFileName("kali-ide")

    _install_excepthook(app)

    state = AppState()
    state.initialize()
    app.setStyleSheet(build_qss(resolve_theme(state.config_service.config.theme)))
    icon = app_icon()
    if not icon.isNull():
        app.setWindowIcon(icon)

    try:
        window = MainWindow(state)
    except Exception:
        detail = traceback.format_exc()
        _write_crash(detail)
        from aura.ui.qt import QMessageBox

        QMessageBox.critical(
            None,
            "KALI IDE could not start",
            "The workspace failed to open. The error was written to the crash log.\n\n"
            + detail.strip().splitlines()[-1],
        )
        return 1
    window.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
