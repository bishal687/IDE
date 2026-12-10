from pathlib import Path

import pytest

try:
    import PySide6  # noqa: F401

    QT_BINDING = "PySide6"
except Exception:
    pytest.skip("No Qt binding available", allow_module_level=True)

from aura.core.state import AppState
from aura.ui.main_window import MainWindow
from aura.ui.theme.tokens import LAYOUT, PANEL


def _window(tmp_path: Path) -> MainWindow:
    state = AppState()
    state.config_service.path = tmp_path / "config.json"
    state.initialize()
    return MainWindow(state)


def test_shell_dimensions_come_from_tokens(qapp, tmp_path: Path) -> None:
    win = _window(tmp_path)
    # A wide window keeps the dock sizes at their requested token widths.
    win.resize(1700, 1000)
    win.show()
    qapp.processEvents()
    assert win.minimumWidth() == LAYOUT["min_window_width"]
    assert win.minimumHeight() == LAYOUT["min_window_height"]
    assert win.nav_rail.width() == PANEL["rail"]
    assert win.header.height() == PANEL["toolbar"]
    assert win.context_dock.isVisible()
    assert abs(win.context_dock.width() - PANEL["sidebar"]) <= 8
    assert abs(win.chat_dock.width() - PANEL["agent"]) <= 8
    win.close()


def test_rail_buttons_track_workspace(qapp, tmp_path: Path) -> None:
    win = _window(tmp_path)
    assert set(win._rail_buttons) == {
        "agent",
        "editor",
        "repository",
        "terminal",
        "git",
        "changes",
        "automation",
        "preview",
        "models",
        "history",
        "settings",
    }
    win._select_workspace("editor")
    assert win._rail_buttons["editor"].isChecked()
    assert not win._rail_buttons["agent"].isChecked()
    assert win.context_sidebar.header.label.text() == "EDITOR"
    win.close()


def test_context_sidebar_shows_real_project_and_files(qapp, tmp_path: Path) -> None:
    ws = tmp_path / "ws"
    ws.mkdir()
    target = ws / "alpha.py"
    target.write_text("x = 1\n", encoding="utf-8")
    win = _window(tmp_path)
    win.open_workspace(str(ws))
    win.editor_tabs.open_file(str(target))
    win._select_workspace("editor")
    qapp.processEvents()

    texts = win.context_sidebar.label_texts()
    assert str(ws.resolve()) in texts
    assert "alpha.py" in texts
    assert "OPEN FILES" in texts

    win._select_workspace("agent")
    assert win.chat_panel.agent_combo.count() == 2
    assert win.chat_panel.agent_combo.itemData(0) == "kilo"
    texts = win.context_sidebar.label_texts()
    assert "AGENT STATUS" in texts
    assert "MODE" in texts
    win.close()


def test_context_toggle_and_actions(qapp, tmp_path: Path) -> None:
    win = _window(tmp_path)
    win.show()
    qapp.processEvents()
    win._toggle_context()
    qapp.processEvents()
    assert not win.context_dock.isVisible()
    win._toggle_context()
    qapp.processEvents()
    assert win.context_dock.isVisible()

    calls: list[str] = []
    win.editor_tabs.open_file = lambda path: calls.append(path)  # type: ignore[method-assign]
    win._on_context_action("agent.new")
    assert win.context_sidebar.current_key() == "agent"
    assert win._rail_buttons["agent"].isChecked()
    win.close()
