"""Asynchronous local command console."""
from __future__ import annotations

import os
from collections.abc import Callable

from aura.core.process_supervisor import ProcessSession, ProcessSupervisor
from aura.ui.qt import (
    QColor,
    QFont,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QPushButton,
    QTabWidget,
    QTextCharFormat,
    QTextCursor,
    QVBoxLayout,
    QWidget,
    Signal,
)
from aura.ui.theme.tokens import DARK as DEFAULT_TOKENS
from aura.ui.widgets.primitives import SectionHeader


class _TerminalSessionWidget(QWidget):
    def __init__(
        self,
        supervisor: ProcessSupervisor | None = None,
        cwd: str | None = None,
        shell: str = "",
        on_output: Callable[[str, str, str], None] | None = None,
        on_finished: Callable[[ProcessSession], None] | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._cwd = cwd or os.getcwd()
        self._tokens: dict = DEFAULT_TOKENS
        self._shell = shell
        self._supervisor = supervisor or ProcessSupervisor()
        self._on_output = on_output
        self._on_finished = on_finished
        self._session_id = ""
        self._commands: list[str] = []
        self._build_ui()

    def _token(self, key: str, fallback: str) -> str:
        return str((self._tokens or DEFAULT_TOKENS).get(key, fallback))

    def set_preferences(self, shell: str, font_family: str, font_size: int) -> None:
        self._shell = shell.strip()
        font = QFont(font_family, font_size)
        font.setStyleHint(QFont.StyleHint.Monospace)
        self.output.setFont(font)
        self.input.setFont(font)

    def apply_theme(self, tokens: dict) -> None:
        """Refresh theme-dependent styling for the terminal surfaces."""
        self._tokens = tokens
        self._style_polish(self.prompt_label)

    def _style_polish(self, widget) -> None:
        widget.style().unpolish(widget)
        widget.style().polish(widget)

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        # ── Session bar ───────────────────────────────────────────────
        session_bar = QWidget()
        session_bar.setObjectName("terminalSessionBar")
        toolbar = QHBoxLayout(session_bar)
        toolbar.setContentsMargins(12, 6, 12, 6)
        toolbar.setSpacing(8)
        self.cwd_label = QLabel(self._cwd)
        self.cwd_label.setObjectName("contextSubtitle")
        toolbar.addWidget(self.cwd_label, 1)
        clear_btn = QPushButton("Clear")
        clear_btn.setObjectName("compactButton")
        clear_btn.setProperty("secondary", True)
        clear_btn.clicked.connect(lambda: self.output.clear())
        toolbar.addWidget(clear_btn)
        kill_btn = QPushButton("Stop")
        kill_btn.setObjectName("compactButton")
        kill_btn.setProperty("danger", True)
        kill_btn.clicked.connect(self.kill_process)
        toolbar.addWidget(kill_btn)
        layout.addWidget(session_bar)

        # ── Output area ───────────────────────────────────────────────
        self.output = QPlainTextEdit()
        self.output.setReadOnly(True)
        font = QFont("JetBrains Mono", 10)
        font.setStyleHint(QFont.StyleHint.Monospace)
        self.output.setFont(font)
        self.output.setObjectName("terminalOutput")
        layout.addWidget(self.output, 1)

        # ── Input row ─────────────────────────────────────────────────
        input_row = QWidget()
        input_row.setObjectName("terminalInputRow")
        input_wrapper = QHBoxLayout(input_row)
        input_wrapper.setContentsMargins(12, 6, 12, 8)
        input_wrapper.setSpacing(8)
        self.prompt_label = QLabel("❯")
        self.prompt_label.setObjectName("terminalPrompt")
        input_wrapper.addWidget(self.prompt_label)
        self.input = QLineEdit()
        self.input.setPlaceholderText("Enter command…")
        self.input.returnPressed.connect(self._run_command)
        self.input.setFont(font)
        self.input.setObjectName("terminalInput")
        input_wrapper.addWidget(self.input, 1)
        layout.addWidget(input_row)

    def set_cwd(self, path: str) -> None:
        self._cwd = path
        self.cwd_label.setText(path)
        self._append(f"[cwd] {path}\n", self._token("text_faint", "#687487"))

    def _run_command(self) -> None:
        cmd = self.input.text().strip()
        if not cmd:
            return
        self.input.clear()
        self._append(f"> {cmd}\n", self._token("accent_soft", "#5798FF"))
        if cmd.lower().startswith("cd "):
            self._handle_cd(cmd[3:].strip())
            return
        active = self._supervisor.get(self._session_id)
        if active is not None and active.finished_at is None:
            self._append(
                "A process is already running. Stop it before running another.\n",
                self._token("error", "#F06464"),
            )
            return
        session = self._supervisor.start(
            cmd,
            cwd=self._cwd,
            title=f"Terminal {len(self._supervisor.list()) + 1}",
            timeout=120,
            scope="terminal",
            shell=self._default_shell(),
            on_output=self._on_output,
            on_finished=self._on_finished,
        )
        self._session_id = session.id
        self._commands.append(cmd)

    def command_history(self, limit: int = 50) -> list[dict[str, object]]:
        history = [
            item
            for item in self._supervisor.history(limit * 4)
            if item.get("scope") == "terminal" and item.get("cwd") == self._cwd
        ]
        return history[:limit]

    def _default_shell(self) -> str:
        if self._shell:
            return self._shell
        if os.name == "nt":
            return os.environ.get("COMSPEC", "powershell.exe")
        return os.environ.get("SHELL", "/bin/sh")

    def _handle_cd(self, arg: str) -> None:
        target = arg.strip('"').strip("'")
        if not target:
            target = os.path.expanduser("~")
        new_path = os.path.abspath(os.path.join(self._cwd, target))
        if os.path.isdir(new_path):
            self._cwd = new_path
            self.cwd_label.setText(self._cwd)
            self._append(f"[cwd] {self._cwd}\n", self._token("text_faint", "#687487"))
        else:
            self._append(f"Directory not found: {target}\n", self._token("error", "#F06464"))

    def _append(self, text: str, color: str | None = None) -> None:
        if color is None:
            color = self._token("terminal_fg", "#E7EAF0")
        cursor = self.output.textCursor()
        cursor.movePosition(QTextCursor.MoveOperation.End)
        char_fmt = QTextCharFormat()
        char_fmt.setForeground(QColor(color))
        cursor.insertText(text, char_fmt)
        self.output.setTextCursor(cursor)
        self.output.ensureCursorVisible()

    def kill_process(self) -> None:
        if self._session_id and self._supervisor.stop(self._session_id):
            self._append("\n[process killed]\n", self._token("warning", "#F4B544"))

    def _on_supervisor_output(self, session_id: str, stream: str, text: str) -> None:
        if session_id == self._session_id:
            err_color = self._token("error", "#F06464") if stream == "stderr" else None
            self._append(text, err_color)

    def _on_supervisor_finished(self, session: ProcessSession) -> None:
        if session.id != self._session_id:
            return
        reason = "timed out" if session.timed_out else "cancelled" if session.cancelled else f"exit {session.exit_code}"
        self._append(f"\n[{reason}]\n", self._token("text_faint", "#687487"))


class TerminalPanel(QWidget):
    """Tabbed command-console workspace sharing the app process supervisor."""

    output_received = Signal(str, str, str)
    process_finished = Signal(object)

    def __init__(
        self,
        supervisor: ProcessSupervisor | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._supervisor = supervisor or ProcessSupervisor()
        self._cwd = os.getcwd()
        self._shell = ""
        self._font_family = "JetBrains Mono"
        self._font_size = 10
        self._tokens: dict | None = DEFAULT_TOKENS
        self.output_received.connect(self._on_supervisor_output)
        self.process_finished.connect(self._on_supervisor_finished)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        # ── Top toolbar ───────────────────────────────────────────────
        toolbar_wrap = QWidget()
        toolbar_wrap.setObjectName("panelToolbar")
        toolbar = QHBoxLayout(toolbar_wrap)
        toolbar.setContentsMargins(12, 8, 12, 8)
        toolbar.setSpacing(6)
        toolbar.addWidget(SectionHeader("Terminal"))
        toolbar.addStretch()
        add_button = QPushButton("+ New")
        add_button.setObjectName("compactButton")
        add_button.setProperty("secondary", True)
        add_button.clicked.connect(self.new_terminal)
        toolbar.addWidget(add_button)
        close_button = QPushButton("Close")
        close_button.setObjectName("compactButton")
        close_button.setProperty("secondary", True)
        close_button.clicked.connect(self.close_current)
        toolbar.addWidget(close_button)
        layout.addWidget(toolbar_wrap)

        self.tabs = QTabWidget()
        self.tabs.setDocumentMode(True)
        self.tabs.setTabsClosable(True)
        self.tabs.tabCloseRequested.connect(self.close_tab)
        layout.addWidget(self.tabs, 1)
        self.new_terminal()

    @property
    def _active(self) -> _TerminalSessionWidget | None:
        widget = self.tabs.currentWidget()
        return widget if isinstance(widget, _TerminalSessionWidget) else None

    @property
    def _cwd(self) -> str:
        active = self._active
        return active._cwd if active is not None else self.__cwd

    @_cwd.setter
    def _cwd(self, value: str) -> None:
        self.__cwd = value

    def new_terminal(self) -> None:
        session = _TerminalSessionWidget(
            self._supervisor,
            cwd=self._cwd,
            shell=self._shell,
            on_output=self.output_received.emit,
            on_finished=self.process_finished.emit,
            parent=self,
        )
        if self._tokens is not None:
            session.apply_theme(self._tokens)
        session.set_preferences(self._shell, self._font_family, self._font_size)
        index = self.tabs.addTab(session, f"Terminal {self.tabs.count() + 1}")
        self.tabs.setCurrentIndex(index)

    def close_current(self) -> None:
        index = self.tabs.currentIndex()
        if index >= 0:
            self.close_tab(index)

    def close_tab(self, index: int) -> None:
        session = self.tabs.widget(index)
        if not isinstance(session, _TerminalSessionWidget):
            return
        session.kill_process()
        self.tabs.removeTab(index)
        session.deleteLater()
        if self.tabs.count() == 0:
            self.new_terminal()

    def set_cwd(self, path: str) -> None:
        self.__cwd = path
        if self._active is not None:
            self._active.set_cwd(path)

    def set_preferences(self, shell: str, font_family: str, font_size: int) -> None:
        self._shell = shell.strip()
        self._font_family = font_family
        self._font_size = font_size
        for index in range(self.tabs.count()):
            session = self.tabs.widget(index)
            if isinstance(session, _TerminalSessionWidget):
                session.set_preferences(shell, font_family, font_size)

    def apply_theme(self, tokens: dict) -> None:
        self._tokens = tokens
        for index in range(self.tabs.count()):
            session = self.tabs.widget(index)
            if isinstance(session, _TerminalSessionWidget):
                session.apply_theme(tokens)

    def _default_shell(self) -> str:
        if self._active is not None:
            return self._active._default_shell()
        if self._shell:
            return self._shell
        return os.environ.get("COMSPEC", "powershell.exe") if os.name == "nt" else os.environ.get("SHELL", "/bin/sh")

    def kill_process(self) -> None:
        if self._active is not None:
            self._active.kill_process()

    def command_history(self, limit: int = 50) -> list[dict[str, object]]:
        return self._active.command_history(limit) if self._active is not None else []

    def _on_supervisor_output(self, session_id: str, stream: str, text: str) -> None:
        for index in range(self.tabs.count()):
            session = self.tabs.widget(index)
            if isinstance(session, _TerminalSessionWidget):
                session._on_supervisor_output(session_id, stream, text)

    def _on_supervisor_finished(self, process_session: ProcessSession) -> None:
        for index in range(self.tabs.count()):
            session = self.tabs.widget(index)
            if isinstance(session, _TerminalSessionWidget):
                session._on_supervisor_finished(process_session)
