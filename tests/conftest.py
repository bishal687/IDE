"""Shared Qt fixture.

One QApplication lives for the whole session, and its widgets are deleted while
the application is still alive. Without this, Qt sometimes crashes when Python
destroys widgets after the application is gone.
"""
from __future__ import annotations

import pytest

try:
    import PySide6  # noqa: F401

    HAS_QT = True
except Exception:
    HAS_QT = False


@pytest.fixture(scope="session")
def qapp():
    if not HAS_QT:
        pytest.skip("No Qt binding available")
    from aura.ui.qt import QApplication

    app = QApplication.instance() or QApplication([])
    yield app
    for widget in app.topLevelWidgets():
        widget.close()
        widget.deleteLater()
    app.processEvents()
