"""Unit tests for the workspace agent tools.

Focus: shell-injection safety of ``run_python`` and command timeout clamping.
"""
from __future__ import annotations

import sys
from pathlib import Path

from aura.core.workspace import WorkspaceManager
from aura.tools.agent_tools import MAX_COMMAND_TIMEOUT, MIN_COMMAND_TIMEOUT, AgentTools, ToolError


def _tools(tmp_path: Path) -> AgentTools:
    ws = WorkspaceManager()
    ws.open(tmp_path)
    return AgentTools(ws)


def test_run_python_does_not_expand_shell_substitution(tmp_path: Path) -> None:
    code = (
        "import os\n"
        "print('$(id)')\n"
        "print('`whoami`')\n"
        "print(r'C:\\Users\\test')\n"
        "print(os.getpid() > 0)\n"
    )
    tools = _tools(tmp_path)
    result = tools.run_python(code=code, timeout=30)

    assert result["exit_code"] == 0, result
    stdout = result["stdout"]
    assert "$(id)" in stdout
    assert "`whoami`" in stdout
    assert r"C:\Users\test" in stdout
    assert "uid=" not in stdout


def test_run_python_writes_script_inside_workspace(tmp_path: Path) -> None:
    tools = _tools(tmp_path)
    result = tools.run_python(code="print('hi')\n", timeout=30)

    assert result["exit_code"] == 0, result
    scripts = list((tmp_path / ".aura" / "tmp").glob("*.py"))
    assert scripts, "run_python must materialise the snippet in the workspace"


def test_run_python_with_file(tmp_path: Path) -> None:
    (tmp_path / "snippet.py").write_text("print('from file')\n", encoding="utf-8")
    tools = _tools(tmp_path)
    result = tools.run_python(file="snippet.py", timeout=30)

    assert result["exit_code"] == 0, result
    assert "from file" in result["stdout"]


def test_run_python_requires_code_or_file(tmp_path: Path) -> None:
    tools = _tools(tmp_path)
    try:
        tools.run_python()
    except ToolError:
        return
    raise AssertionError("run_python must reject an empty request")


def test_timeout_is_clamped(tmp_path: Path) -> None:
    tools = _tools(tmp_path)
    assert tools._clamp_timeout(0) == MIN_COMMAND_TIMEOUT
    assert tools._clamp_timeout(100000) == MAX_COMMAND_TIMEOUT
    assert tools._clamp_timeout(120) == 120


def test_run_command_accepts_out_of_range_timeout(tmp_path: Path) -> None:
    tools = _tools(tmp_path)
    result = tools.run_command(f'"{sys.executable}" -c "print(1)"', timeout=1)
    assert result["exit_code"] == 0, result
    assert "1" in result["stdout"]
