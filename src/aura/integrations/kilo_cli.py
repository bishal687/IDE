"""Compatibility runner for the separately installed Kilo CLI.

The structured ACP client lives in ``kilo_acp``. This module intentionally
keeps only Kilo's legacy text-streaming path for versions without ACP.
"""
from __future__ import annotations

import re
import shutil
import subprocess
import threading
from collections.abc import Callable
from dataclasses import dataclass

from aura.integrations.kilo_process import (
    process_group_options,
    resolve_kilo_path,
    terminate_process_tree,
)

ANSI_RE = re.compile(r"\x1b\[[0-9;?]*[A-Za-z]")


def strip_ansi(text: str) -> str:
    return ANSI_RE.sub("", text)


@dataclass
class KiloStatus:
    available: bool
    path: str = ""
    version: str = ""
    error: str = ""
    acp_supported: bool = False


class KiloCLI:
    """Version probe and deliberate legacy ``kilo run`` fallback."""

    def __init__(self, binary: str = "kilo") -> None:
        self.binary = binary
        self._proc: subprocess.Popen | None = None
        self._process_lock = threading.Lock()

    def _command(self, path: str) -> list[str]:
        return resolve_kilo_path(path)

    def status(self, timeout: float = 15.0) -> KiloStatus:
        path = shutil.which(self.binary)
        if not path:
            return KiloStatus(False, error="kilo command not found in PATH")
        try:
            proc = subprocess.run(
                [*self._command(path), "--version"],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=timeout,
            )
        except (OSError, subprocess.SubprocessError, RuntimeError) as exc:
            return KiloStatus(False, path=path, error=f"{type(exc).__name__}: {exc}")
        version = strip_ansi(proc.stdout).strip().splitlines()
        if proc.returncode != 0 or not version:
            error = strip_ansi(proc.stderr).strip() or "Kilo did not return a version"
            return KiloStatus(False, path=path, error=error)
        try:
            acp_help = subprocess.run(
                [*self._command(path), "acp", "--help"],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=timeout,
            )
        except (OSError, subprocess.SubprocessError, RuntimeError):
            return KiloStatus(True, path=path, version=version[-1])
        help_text = strip_ansi(f"{acp_help.stdout}\n{acp_help.stderr}")
        return KiloStatus(
            True,
            path=path,
            version=version[-1],
            acp_supported=(
                acp_help.returncode == 0 and "Agent Client Protocol" in help_text
            ),
        )

    def available_models(self, timeout: float = 30.0) -> list[str]:
        """Return all model IDs reported by ``kilo models``, or an empty list on failure."""
        path = shutil.which(self.binary)
        if not path:
            return []
        try:
            proc = subprocess.run(
                [*self._command(path), "models"],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=timeout,
            )
        except (OSError, subprocess.SubprocessError, RuntimeError):
            return []
        if proc.returncode != 0:
            return []
        found: list[str] = []
        seen: set[str] = set()
        for line in strip_ansi(proc.stdout).splitlines():
            name = line.strip()
            if name and "/" in name and " " not in name and name not in seen:
                seen.add(name)
                found.append(name)
        return found

    def free_models(self, timeout: float = 30.0) -> list[str]:
        """Return model IDs Kilo labels as free, or an empty list on failure."""
        return [
            name for name in self.available_models(timeout=timeout)
            if "free" in name.lower()
        ]

    def discover_models_grouped(self, timeout: float = 30.0) -> dict[str, list[str]]:
        """Return Kilo models grouped into free, local Ollama, other, and all lists."""
        all_models = self.available_models(timeout=timeout)
        free = [m for m in all_models if "free" in m.lower()]
        local = [m for m in all_models if m.startswith("ollama/")]
        other = [m for m in all_models if m not in free and m not in local]
        return {"free": free, "local": local, "other": other, "all": all_models}

    def auth_status(self, timeout: float = 10.0) -> dict[str, str | bool]:
        """Probe Kilo CLI authentication status safely without mutating credentials."""
        path = shutil.which(self.binary)
        if not path:
            return {"authenticated": False, "summary": "kilo not found in PATH"}
        for subcmd in (["auth", "status"], ["whoami"]):
            try:
                proc = subprocess.run(
                    [*self._command(path), *subcmd],
                    capture_output=True,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                    timeout=timeout,
                )
            except (OSError, subprocess.SubprocessError, RuntimeError):
                continue
            combined = strip_ansi(f"{proc.stdout}\n{proc.stderr}").strip()
            if proc.returncode == 0 and combined:
                lower = combined.lower()
                unauth = any(tok in lower for tok in ("not logged", "unauthenticated", "login required"))
                return {"authenticated": not unauth, "summary": combined.splitlines()[0][:120]}
        return {"authenticated": False, "summary": "Unknown auth status"}

    def run_stream(
        self,
        prompt: str,
        *,
        model: str = "",
        cwd: str | None = None,
        auto_approve: bool = False,
        on_line: Callable[[str], None] | None = None,
        cancelled: Callable[[], bool] | None = None,
    ) -> int:
        """Run ``kilo run`` and stream text lines. Returns the exit code."""
        path = shutil.which(self.binary)
        if not path:
            raise RuntimeError("kilo command not found in PATH")
        args = [*self._command(path), "run", prompt]
        if model:
            args.extend(["-m", model])
        if auto_approve:
            args.append("--auto")
        proc = subprocess.Popen(
            args,
            cwd=cwd,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
            errors="replace",
            bufsize=1,
            **process_group_options(),
        )
        with self._process_lock:
            self._proc = proc
        assert proc.stdout is not None
        try:
            for line in proc.stdout:
                if cancelled is not None and cancelled():
                    self.terminate_current()
                    break
                clean = strip_ansi(line).rstrip("\r\n")
                if clean and on_line is not None:
                    on_line(clean)
        finally:
            close = getattr(proc.stdout, "close", None)
            if close is not None:
                close()
        try:
            return proc.wait(timeout=30)
        except subprocess.TimeoutExpired:
            self.terminate_current()
            return proc.wait(timeout=10)
        finally:
            with self._process_lock:
                if self._proc is proc:
                    self._proc = None

    def terminate_current(self) -> None:
        with self._process_lock:
            proc = self._proc
        if proc is not None:
            terminate_process_tree(proc)

    def cancel_current(self) -> None:
        """Stop the active legacy runner."""
        self.terminate_current()
