"""Qt binding compatibility layer.

Prefers PySide6, falls back to PyQt6.
"""
from __future__ import annotations

try:
    from PySide6 import QtCore  # type: ignore
    from PySide6.QtCore import *  # noqa: F403
    from PySide6.QtGui import *  # noqa: F403
    from PySide6.QtWidgets import *  # noqa: F403

    QT_BINDING = "PySide6"
    Signal = QtCore.Signal
    Slot = QtCore.Slot
    Property = QtCore.Property
except Exception:
    from PyQt6 import QtCore  # type: ignore
    from PyQt6.QtCore import *  # noqa: F403
    from PyQt6.QtGui import *  # noqa: F403
    from PyQt6.QtWidgets import *  # noqa: F403

    QT_BINDING = "PyQt6"
    Signal = QtCore.pyqtSignal
    Slot = QtCore.pyqtSlot
    Property = QtCore.pyqtProperty
