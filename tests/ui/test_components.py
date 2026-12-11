import pytest

try:
    import PySide6  # noqa: F401
except Exception:
    try:
        import PyQt6  # noqa: F401
    except Exception:
        pytest.skip("No Qt binding available", allow_module_level=True)

from aura.ai.model_manager import ModelManager
from aura.core.config import AppConfig
from aura.core.process_supervisor import ProcessSession, ProcessSupervisor
from aura.ui.dialogs.model_dialog import ModelDialog
from aura.ui.qt import QApplication, QMessageBox, QPlainTextEdit
from aura.ui.widgets.editor_tabs import EditorTabs
from aura.ui.widgets.output_panel import OutputPanel
from aura.ui.widgets.search_panel import SearchPanel
from aura.ui.widgets.settings_workspace import SettingsWorkspace
from aura.ui.widgets.terminal_panel import TerminalPanel


@pytest.fixture(scope="session")
def qapp():
    return QApplication.instance() or QApplication([])


def test_output_panel(qapp):
    panel = OutputPanel()
    panel.log("hello")
    panel.add_problem("Error", "boom", "file.py", 3)
    assert panel.output.toPlainText().strip() == "hello"
    assert panel.problems.rowCount() == 1
    panel.close()


def test_search_panel(qapp, tmp_path):
    (tmp_path / "a.txt").write_text("needle here\n", encoding="utf-8")
    panel = SearchPanel()
    panel.set_root(str(tmp_path))
    panel.query_edit.setText("needle")
    panel.start_search()
    for _ in range(200):
        qapp.processEvents()
        from aura.ui.qt import QThreadPool

        QThreadPool.globalInstance().waitForDone(20)
        if panel.results.topLevelItemCount() >= 1:
            break
    assert panel.results.topLevelItemCount() >= 1
    panel.close()


def test_terminal_panel(qapp):
    panel = TerminalPanel()
    panel.set_cwd(str(panel._cwd))
    panel.close()


def test_terminal_tabs_keep_cwd_and_ignore_late_closed_tab_output(
    qapp, tmp_path, monkeypatch
):
    first_dir = tmp_path / "first"
    first_dir.mkdir()
    supervisor = ProcessSupervisor()
    callbacks = {}

    def fake_start(command, **kwargs):
        callbacks["output"] = kwargs["on_output"]
        callbacks["finished"] = kwargs["on_finished"]
        return ProcessSession(
            id="closed-tab-session",
            title="Terminal",
            command=command,
            cwd=kwargs["cwd"],
        )

    monkeypatch.setattr(supervisor, "start", fake_start)
    panel = TerminalPanel(supervisor)
    first = panel._active
    assert first is not None
    first.set_cwd(str(tmp_path))
    first._handle_cd("first")
    first.input.setText("echo ignored")
    first._run_command()

    panel.new_terminal()
    second = panel._active
    assert second is not None
    assert second._cwd == str(first_dir)
    second._handle_cd("..")
    assert second._cwd == str(tmp_path)
    assert first._cwd == str(first_dir)

    panel.close_tab(0)
    callbacks["output"]("closed-tab-session", "stdout", "late output\n")
    callbacks["finished"](
        ProcessSession(
            id="closed-tab-session",
            title="Terminal",
            command="echo ignored",
            cwd=str(tmp_path),
            exit_code=0,
        )
    )

    assert "late output" not in second.output.toPlainText()
    panel.close()


def test_settings_workspace_collects_only_active_preferences(qapp):
    cfg = AppConfig()
    workspace = SettingsWorkspace(cfg)
    workspace.editor_font_size.setValue(13)
    workspace.terminal_shell.setText("local-shell")
    workspace.temperature.setValue(0.7)
    workspace.budget_enabled.setChecked(False)
    workspace.permission_mode.setCurrentIndex(workspace.permission_mode.findData("supervised"))

    updated = workspace.updated_config()
    assert updated.editor.font_size == 13
    assert updated.terminal.shell == "local-shell"
    assert updated.ai.temperature == 0.7
    assert updated.ai.session_budget_usd is None
    assert updated.approval.mode == "supervised"
    workspace.close()


def test_model_dialog_explains_when_ollama_has_no_installed_models(
    qapp, monkeypatch
):
    dialog = ModelDialog(AppConfig())
    messages = []

    async def no_models(_self):
        return []

    monkeypatch.setattr(ModelManager, "list_models", no_models)
    monkeypatch.setattr(
        QMessageBox,
        "warning",
        lambda *_args: messages.append(_args),
    )

    dialog._test_connection()

    assert messages
    assert messages[0][1] == "Ollama has no models"
    assert "ollama pull qwen2.5-coder:3b" in messages[0][2]
    dialog.close()


def test_editor_preferences_apply_to_new_tabs(qapp):
    tabs = EditorTabs()
    tabs.set_preferences("Consolas", 15, 2, True)
    editor = tabs.new_untitled()
    assert editor.editor.font().pointSize() == 15
    assert editor.tab_width() == 2
    assert editor.editor.lineWrapMode() == QPlainTextEdit.LineWrapMode.WidgetWidth
    tabs.close()


def test_editor_tabs(qapp, tmp_path):
    f = tmp_path / "x.py"
    f.write_text("print(1)\n", encoding="utf-8")
    tabs = EditorTabs()
    tabs.open_file(str(f))
    assert tabs.count() == 1
    assert tabs.current_editor() is not None
    tabs.close()
