"""Kilo discovery and process lifecycle tests."""
from __future__ import annotations

import subprocess
from pathlib import Path
from types import SimpleNamespace

import pytest

from aura.integrations import kilo_process


def _npm_installation(tmp_path: Path) -> tuple[Path, Path, Path]:
    root = tmp_path / "npm-prefix"
    entry = root / "node_modules" / "@kilocode" / "cli" / "bin" / "kilo"
    entry.parent.mkdir(parents=True)
    entry.write_text("", encoding="utf-8")
    node = root / "node.exe"
    node.write_text("", encoding="utf-8")
    shim = root / "kilo.CMD"
    shim.write_text(
        '@ECHO off\n"%~dp0%\\node_modules\\@kilocode\\cli\\bin\\kilo" %*\n',
        encoding="utf-8",
    )
    return shim, node, entry


def test_discovers_kilo_and_resolves_package_from_npm_shim(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    shim, node, entry = _npm_installation(tmp_path)
    monkeypatch.setattr(kilo_process.shutil, "which", lambda name: str(shim if name == "kilo" else ""))

    assert kilo_process.resolve_kilo_command() == [str(node), str(entry)]


def test_discovers_node_from_path_when_not_next_to_shim(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    shim, _node, entry = _npm_installation(tmp_path)
    (shim.parent / "node.exe").unlink()
    monkeypatch.setattr(
        kilo_process.shutil,
        "which",
        lambda name: str(shim) if name == "kilo" else "C:\\node\\node.exe",
    )

    assert kilo_process.resolve_kilo_command() == ["C:\\node\\node.exe", str(entry)]


def test_missing_kilo_is_explicit(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(kilo_process.shutil, "which", lambda _name: None)

    with pytest.raises(kilo_process.KiloInstallationError, match="not found"):
        kilo_process.resolve_kilo_command()


def test_missing_node_is_explicit(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    shim, _node, _entry = _npm_installation(tmp_path)
    (shim.parent / "node.exe").unlink()
    monkeypatch.setattr(
        kilo_process.shutil,
        "which",
        lambda name: str(shim) if name == "kilo" else None,
    )

    with pytest.raises(kilo_process.KiloInstallationError, match="Node.js"):
        kilo_process.resolve_kilo_command()


def test_unrecognized_npm_shim_does_not_launch_shim(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    shim = tmp_path / "kilo.cmd"
    shim.write_text("@echo off\n", encoding="utf-8")
    monkeypatch.setattr(kilo_process.shutil, "which", lambda _name: str(shim))

    with pytest.raises(kilo_process.KiloInstallationError, match="Node CLI entry point"):
        kilo_process.resolve_kilo_command()


def test_process_tree_termination_uses_target_pid_on_windows(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    proc = SimpleNamespace(
        pid=541,
        poll=lambda: None,
        send_signal=lambda _signal: (_ for _ in ()).throw(OSError("no console")),
        wait=lambda timeout=None: (_ for _ in ()).throw(subprocess.TimeoutExpired("kilo", timeout)),
        kill=lambda: None,
    )
    calls: list[list[str]] = []

    def fake_run(args, **_kwargs):
        calls.append(args)
        return SimpleNamespace(returncode=0)

    monkeypatch.setattr(kilo_process, "os", SimpleNamespace(name="nt"))
    monkeypatch.setattr(kilo_process.subprocess, "run", fake_run)

    kilo_process.terminate_process_tree(proc, grace_period=0.1)

    assert calls == [["taskkill", "/PID", "541", "/T", "/F"]]


def test_launch_acp_keeps_protocol_stdout_separate(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    captured: dict = {}
    fake_proc = object()
    monkeypatch.setattr(
        kilo_process,
        "resolve_kilo_command",
        lambda _binary: ["C:\\node\\node.exe", "C:\\npm\\kilo"],
    )

    def fake_popen(args, **kwargs):
        captured["args"] = args
        captured["kwargs"] = kwargs
        return fake_proc

    monkeypatch.setattr(kilo_process.subprocess, "Popen", fake_popen)

    assert kilo_process.launch_acp_process(cwd=str(tmp_path)) is fake_proc
    assert captured["args"][-4:] == ["--log-level", "ERROR", "--cwd", str(tmp_path)]
    assert captured["kwargs"]["stdout"] == subprocess.PIPE
    assert captured["kwargs"]["stderr"] == subprocess.PIPE
    assert captured["kwargs"]["stdin"] == subprocess.PIPE
