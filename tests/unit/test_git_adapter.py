"""Unit tests for the subprocess-based Git adapter."""
from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

from aura.integrations.git import GitAdapter


def _git_available() -> bool:
    try:
        subprocess.run(["git", "--version"], capture_output=True, check=True)
        return True
    except Exception:
        return False


pytestmark = pytest.mark.skipif(not _git_available(), reason="git not installed")


def _init_repo(path: Path) -> Path:
    path.mkdir(parents=True, exist_ok=True)
    run = lambda *a: subprocess.run(  # noqa: E731
        ["git", *a], cwd=path, capture_output=True, check=True, text=True
    )
    run("init", "-q")
    run("config", "user.email", "test@example.com")
    run("config", "user.name", "Test")
    run("config", "commit.gpgsign", "false")
    return path


def test_is_repo_true_and_false(tmp_path: Path) -> None:
    repo = _init_repo(tmp_path / "repo")
    assert GitAdapter(repo).is_repo() is True

    # A subdirectory of a real repo still counts as inside the work tree,
    # so the negative case must live outside any repo.
    plain = tmp_path / "plain"
    plain.mkdir()
    adapter = GitAdapter(plain)
    if adapter.is_repo():
        pytest.skip("temp directory is nested inside a git repository")
    assert adapter.is_repo() is False


def test_status_reports_untracked_and_modified(tmp_path: Path) -> None:
    repo = _init_repo(tmp_path / "repo")
    (repo / "tracked.txt").write_text("one\n", encoding="utf-8")
    subprocess.run(["git", "add", "."], cwd=repo, capture_output=True, check=True)
    subprocess.run(["git", "commit", "-qm", "init"], cwd=repo, capture_output=True, check=True)

    (repo / "tracked.txt").write_text("one\ntwo\n", encoding="utf-8")
    (repo / "fresh.txt").write_text("new\n", encoding="utf-8")

    status = GitAdapter(repo).status()
    paths = {e.path for e in status.entries}
    assert "tracked.txt" in paths
    assert "fresh.txt" in paths
    assert status.branch  # a branch name should be parsed


def test_diff_shows_change(tmp_path: Path) -> None:
    repo = _init_repo(tmp_path / "repo")
    f = repo / "a.txt"
    f.write_text("hello\n", encoding="utf-8")
    subprocess.run(["git", "add", "."], cwd=repo, capture_output=True, check=True)
    subprocess.run(["git", "commit", "-qm", "init"], cwd=repo, capture_output=True, check=True)

    f.write_text("hello\nworld\n", encoding="utf-8")
    diff = GitAdapter(repo).diff("a.txt")
    assert "+world" in diff


def test_log_returns_commits(tmp_path: Path) -> None:
    repo = _init_repo(tmp_path / "repo")
    (repo / "a.txt").write_text("x\n", encoding="utf-8")
    subprocess.run(["git", "add", "."], cwd=repo, capture_output=True, check=True)
    subprocess.run(
        ["git", "commit", "-qm", "first commit"],
        cwd=repo, capture_output=True, check=True,
    )

    entries = GitAdapter(repo).log(5)
    assert len(entries) >= 1
    assert entries[0]["subject"] == "first commit"
    assert len(entries[0]["hash"]) == 40


def test_status_degrades_gracefully_outside_repo(tmp_path: Path) -> None:
    """The Git panel must not crash when a folder isn't a repo."""
    plain = tmp_path / "plain"
    plain.mkdir()
    adapter = GitAdapter(plain)
    if adapter.is_repo():
        pytest.skip("temp directory is nested inside a git repository")
    status = adapter.status()
    assert status.entries == []
    assert "not a git repository" in status.branch
