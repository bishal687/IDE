"""Unit tests for the local permission policy and diff renderer."""
from aura.core.permissions import check_command_policy, decide, is_blocked, is_install, normalize_mode
from aura.ui.widgets.diff_view import diff_lines


def test_read_tools_run_in_every_mode() -> None:
    for mode in ("supervised", "trusted", "advanced"):
        assert decide(mode, "read_file", {"path": "a.py"}) == "allow"
        assert decide(mode, "search_code", {"query": "x"}) == "allow"


def test_supervised_asks_for_every_mutation() -> None:
    assert decide("supervised", "write_file", {"path": "a.py"}) == "ask"
    assert decide("supervised", "edit_file", {"path": "a.py"}) == "ask"
    assert decide("supervised", "run_command", {"command": "pytest -q"}) == "ask"


def test_trusted_allows_ordinary_work() -> None:
    assert decide("trusted", "write_file", {"path": "a.py"}) == "allow"
    assert decide("trusted", "edit_file", {"path": "a.py"}) == "allow"
    assert decide("trusted", "run_command", {"command": "pytest -q"}) == "allow"
    assert decide("trusted", "run_project", {"command": "npm test"}) == "allow"


def test_trusted_asks_for_risky_work() -> None:
    assert decide("trusted", "delete_file", {"path": "a.py"}) == "ask"
    assert decide("trusted", "run_command", {"command": "pip install fastapi"}) == "ask"
    assert decide("trusted", "run_command", {"command": "sudo apt update"}) == "deny"
    assert decide("trusted", "run_command", {"command": "rm -rf /"}) == "deny"


def test_advanced_allows_more_but_not_blocked_commands() -> None:
    assert decide("advanced", "delete_file", {"path": "a.py"}) == "allow"
    assert decide("advanced", "run_command", {"command": "npm install left-pad"}) == "allow"
    assert decide("advanced", "run_command", {"command": "git push --force"}) == "deny"


def test_user_deny_patterns_cannot_weaken_the_defaults() -> None:
    assert decide("trusted", "run_command", {"command": "pytest -q"}, [r"echo"]) == "allow"
    assert decide("trusted", "run_command", {"command": "echo hi"}, [r"echo"]) == "deny"
    assert decide("advanced", "run_command", {"command": "echo hi"}, [r"echo"]) == "deny"


def test_destructive_variants_are_hard_denied() -> None:
    variants = [
        "rm -rf /",
        "rm -fr /",
        "sudo rm -rf /",
        "bash -c 'rm -rf /'",
        "rm -rf ~",
    ]
    for command in variants:
        for mode in ("supervised", "trusted", "advanced"):
            assert decide(mode, "run_command", {"command": command}) == "deny", command
            assert check_command_policy(mode, command)[0] == "deny", command
        assert is_blocked(command)


def test_ordinary_deletions_still_ask() -> None:
    assert decide("trusted", "run_command", {"command": "rm -f build/tmp.log"}) == "allow"
    assert decide("trusted", "delete_file", {"path": "a.py"}) == "ask"


def test_command_helpers() -> None:
    assert is_blocked("rm -rf /")
    assert not is_blocked("pytest -q")
    assert is_install("npm install react")
    assert not is_install("npm run build")
    assert normalize_mode("nonsense") == "supervised"


def test_diff_lines_marks_changes() -> None:
    lines = diff_lines("a\nb\n", "a\nc\n")
    kinds = [kind for kind, _ in lines]
    assert "add" in kinds
    assert "del" in kinds
    assert any(text == "c" for kind, text in lines if kind == "add")


def test_diff_lines_reports_identical_text() -> None:
    lines = diff_lines("same\n", "same\n")
    assert lines and lines[0][0] == "note"
