"""Unit tests for agent mode definitions and tool gating."""
from __future__ import annotations

from aura.agent.modes import MODES, get_mode


def test_all_expected_modes_exist() -> None:
    assert set(MODES) == {"code", "plan", "ask", "debug"}


def test_get_mode_returns_named_mode() -> None:
    m = get_mode("plan")
    assert m.name == "plan"
    assert "plan" in m.label.lower()


def test_get_mode_falls_back_to_code() -> None:
    m = get_mode("does-not-exist")
    assert m.name == "code"


def test_code_mode_allows_everything() -> None:
    assert get_mode("code").allowed_tools is None


def test_read_only_modes_exclude_mutating_tools() -> None:
    mutating = {
        "write_file", "edit_file", "delete_file",
        "run_command", "run_python", "run_project",
    }
    for name in ("plan", "ask"):
        allowed = get_mode(name).allowed_tools
        assert allowed is not None, f"{name} must restrict tools"
        assert not (set(allowed) & mutating), f"{name} must not allow mutating tools"


def test_read_only_modes_keep_read_tools() -> None:
    for name in ("plan", "ask"):
        allowed = get_mode(name).allowed_tools
        assert "read_file" in allowed
        assert "list_files" in allowed
        assert "search_code" in allowed


def test_debug_mode_allows_all() -> None:
    assert get_mode("debug").allowed_tools is None


def test_every_mode_has_a_system_prompt() -> None:
    for name, mode in MODES.items():
        assert mode.system_prompt.strip(), f"{name} has an empty system prompt"
