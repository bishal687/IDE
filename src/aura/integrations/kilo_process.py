"""Kilo CLI discovery and Windows-safe process lifecycle helpers."""
from __future__ import annotations

import os
import re
import shutil
import signal
import subprocess
from pathlib import Path
from typing import Any


class KiloInstallationError(RuntimeError):
    """Raised when the installed Kilo command cannot be launched reliably."""


def _shim_entry(shim: Path) -> Path | None:
    try:
        contents = shim.read_text(encoding="utf-8", errors="replace")
    except OSError:
        contents = ""

    match = re.search(r'(?i)"%~?dp0%?\\([^"]+)"', contents)
    if match:
        entry = shim.parent / Path(match.group(1).replace("\\", os.sep))
        if entry.is_file():
            return entry

    candidate = shim.parent / "node_modules" / "@kilocode" / "cli" / "bin" / "kilo"
    return candidate if candidate.is_file() else None


def resolve_kilo_path(path: str) -> list[str]:
    """Resolve an already-discovered Kilo path to a directly launchable command."""
    shim = Path(path)
    if shim.suffix.lower() not in {".cmd", ".bat"}:
        return [path]

    entry = _shim_entry(shim)
    if entry is None:
        raise KiloInstallationError(
            "The Kilo Windows npm shim was found, but its Node CLI entry point could not "
            "be resolved. Reinstall Kilo or check the npm installation."
        )

    adjacent_node = shim.parent / "node.exe"
    node = str(adjacent_node) if adjacent_node.is_file() else shutil.which("node")
    if not node:
        raise KiloInstallationError(
            "Kilo is installed, but Node.js could not be found beside the npm shim or on PATH."
        )
    return [node, str(entry)]


def resolve_kilo_command(binary: str = "kilo") -> list[str]:
    """Discover Kilo on PATH and resolve its npm shim to the Node entry point."""
    path = shutil.which(binary)
    if not path:
        raise KiloInstallationError("kilo command not found in PATH")
    return resolve_kilo_path(path)


def process_group_options() -> dict[str, Any]:
    if os.name == "nt":
        return {"creationflags": getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)}
    return {"start_new_session": True}


def terminate_process_tree(proc: subprocess.Popen, grace_period: float = 3.0) -> None:
    """Stop a launched process and its descendants, escalating only for this PID."""
    if proc.poll() is not None:
        return

    if os.name == "nt":
        try:
            proc.send_signal(getattr(signal, "CTRL_BREAK_EVENT", signal.SIGTERM))
            proc.wait(timeout=grace_period)
            return
        except (OSError, subprocess.SubprocessError, AttributeError):
            pass

        try:
            subprocess.run(
                ["taskkill", "/PID", str(proc.pid), "/T", "/F"],
                capture_output=True,
                timeout=max(grace_period, 1.0),
                check=False,
            )
        except (OSError, subprocess.SubprocessError):
            pass
    else:
        try:
            os.killpg(proc.pid, signal.SIGTERM)
            proc.wait(timeout=grace_period)
            return
        except (OSError, subprocess.SubprocessError):
            pass

    if proc.poll() is None:
        try:
            proc.kill()
            proc.wait(timeout=max(grace_period, 1.0))
        except (OSError, subprocess.SubprocessError):
            pass


def launch_acp_process(
    binary: str = "kilo",
    *,
    cwd: str,
) -> subprocess.Popen:
    """Start Kilo ACP with protocol stdout isolated from diagnostics."""
    command = resolve_kilo_command(binary)
    command.extend(["acp", "--log-level", "ERROR", "--cwd", cwd])
    try:
        return subprocess.Popen(
            command,
            cwd=cwd,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            errors="replace",
            bufsize=1,
            **process_group_options(),
        )
    except OSError as exc:
        raise KiloInstallationError(f"Unable to start Kilo ACP: {exc}") from exc
