"""Local process supervision for terminals and agent-managed commands."""
from __future__ import annotations

import os
import subprocess
import threading
import time
import uuid
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path


@dataclass
class ProcessSession:
    id: str
    title: str
    command: str
    cwd: str
    scope: str = "process"
    project_id: str = ""
    task_id: str = ""
    shell: str = ""
    argv: list[str] = field(default_factory=list)
    process: subprocess.Popen | None = None
    started_at: float = 0.0
    finished_at: float | None = None
    exit_code: int | None = None
    output: list[str] = field(default_factory=list)
    stdout: list[str] = field(default_factory=list)
    stderr: list[str] = field(default_factory=list)
    output_bytes: int = 0
    cancelled: bool = False
    timed_out: bool = False
    _done: threading.Event = field(default_factory=threading.Event, repr=False)


class ProcessSupervisor:
    """Start, stream, history-track and terminate local processes."""

    def __init__(self) -> None:
        self._sessions: dict[str, ProcessSession] = {}
        self._lock = threading.RLock()

    def start(
        self,
        command: str,
        *,
        cwd: str,
        title: str = "",
        timeout: int = 120,
        env: dict[str, str] | None = None,
        scope: str = "process",
        project_id: str = "",
        task_id: str = "",
        shell: str = "",
        argv: list[str] | None = None,
        on_output: Callable[[str, str, str], None] | None = None,
        on_finished: Callable[[ProcessSession], None] | None = None,
    ) -> ProcessSession:
        if timeout <= 0:
            raise ValueError("timeout must be greater than zero")
        session_id = uuid.uuid4().hex[:12]
        work_dir = str(Path(cwd).resolve())
        session = ProcessSession(
            id=session_id,
            title=title or f"Terminal {len(self._sessions) + 1}",
            command=command,
            cwd=work_dir,
            scope=scope,
            project_id=project_id,
            task_id=task_id,
            shell=shell,
            argv=list(argv) if argv else [],
            started_at=time.time(),
        )
        with self._lock:
            self._sessions[session_id] = session

        thread = threading.Thread(
            target=self._run,
            args=(session, timeout, env, on_output, on_finished),
            name=f"kali-process-{session_id}",
            daemon=True,
        )
        thread.start()
        return session

    def _run(
        self,
        session: ProcessSession,
        timeout: int,
        env: dict[str, str] | None,
        on_output: Callable[[str, str, str], None] | None,
        on_finished: Callable[[ProcessSession], None] | None,
    ) -> None:
        if session.cancelled:
            session.exit_code = -1
            session.finished_at = time.time()
            try:
                if on_finished is not None:
                    on_finished(session)
            finally:
                session._done.set()
            return
        try:
            if session.argv:
                proc = subprocess.Popen(
                    list(session.argv),
                    cwd=session.cwd,
                    shell=False,
                    stdin=subprocess.DEVNULL,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                    bufsize=1,
                    env=_merged_environment(env),
                )
            else:
                proc = subprocess.Popen(
                    _shell_command(session.command, session.shell),
                    cwd=session.cwd,
                    shell=not bool(session.shell),
                    stdin=subprocess.DEVNULL,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                    bufsize=1,
                    env=_merged_environment(env),
                )
            session.process = proc
            if session.cancelled:
                terminate_process(proc)
            stdout_thread = threading.Thread(
                target=self._drain,
                args=(session, proc.stdout, "stdout", on_output),
                daemon=True,
            )
            stderr_thread = threading.Thread(
                target=self._drain,
                args=(session, proc.stderr, "stderr", on_output),
                daemon=True,
            )
            stdout_thread.start()
            stderr_thread.start()

            deadline = time.monotonic() + timeout
            while proc.poll() is None:
                if time.monotonic() >= deadline:
                    session.timed_out = True
                    terminate_process(proc)
                    break
                time.sleep(0.05)

            stdout_thread.join(timeout=2)
            stderr_thread.join(timeout=2)
            session.exit_code = proc.returncode
            session.finished_at = time.time()
        except Exception as exc:
            session.exit_code = -1
            session.finished_at = time.time()
            error = f"[process error] {type(exc).__name__}: {exc}\n"
            session.output.append(error)
            session.stderr.append(error)
            if on_output is not None:
                on_output(session.id, "stderr", error)

        try:
            if on_finished is not None:
                on_finished(session)
        finally:
            session._done.set()

    def _drain(
        self,
        session: ProcessSession,
        stream,
        stream_name: str,
        on_output: Callable[[str, str, str], None] | None,
    ) -> None:
        if stream is None:
            return
        try:
            for line in iter(stream.readline, ""):
                if not line:
                    break
                with self._lock:
                    session.output.append(line)
                    session.output_bytes += len(line.encode("utf-8", errors="replace"))
                    (session.stdout if stream_name == "stdout" else session.stderr).append(line)
                    if session.output_bytes > 2_000_000:
                        session.output = session.output[-1000:]
                        session.output.insert(0, "[output truncated]\n")
                        session.stdout = session.stdout[-500:]
                        session.stderr = session.stderr[-500:]
                        session.output_bytes = sum(
                            len(text.encode("utf-8", errors="replace"))
                            for text in session.stdout + session.stderr
                        )
                if on_output is not None:
                    on_output(session.id, stream_name, line)
        except Exception:
            return

    def get(self, session_id: str) -> ProcessSession | None:
        with self._lock:
            return self._sessions.get(session_id)

    def list(self) -> list[ProcessSession]:
        with self._lock:
            return list(self._sessions.values())

    def history(self, limit: int = 50) -> list[dict[str, object]]:
        sessions = sorted(
            self._sessions.values(),
            key=lambda item: item.started_at,
            reverse=True,
        )
        return [
            {
                "id": item.id,
                "title": item.title,
                "command": item.command,
                "cwd": item.cwd,
                "scope": item.scope,
                "project_id": item.project_id,
                "task_id": item.task_id,
                "shell": item.shell,
                "started_at": item.started_at,
                "finished_at": item.finished_at,
                "exit_code": item.exit_code,
                "timed_out": item.timed_out,
                "cancelled": item.cancelled,
            }
            for item in sessions[:limit]
        ]

    def wait(self, session_id: str, timeout: float | None = None) -> ProcessSession | None:
        session = self.get(session_id)
        if session is None or not session._done.wait(timeout):
            return None
        return session

    def output(self, session_id: str) -> str:
        session = self.get(session_id)
        return "".join(session.output) if session is not None else ""

    def stop(self, session_id: str) -> bool:
        session = self.get(session_id)
        if session is None or session.finished_at is not None:
            return False
        session.cancelled = True
        if session.process is not None:
            terminate_process(session.process)
        return True


def _shell_command(command: str, shell: str) -> str | list[str]:
    if not shell:
        return command
    name = Path(shell).name.lower()
    if name in {"powershell.exe", "powershell", "pwsh.exe", "pwsh"}:
        return [shell, "-NoLogo", "-NoProfile", "-Command", command]
    if name in {"cmd.exe", "cmd"}:
        return [shell, "/d", "/s", "/c", command]
    if os.name == "nt":
        return [shell, "-Command", command]
    return [shell, "-lc", command]


def _merged_environment(overrides: dict[str, str] | None) -> dict[str, str] | None:
    if overrides is None:
        return None
    environment = os.environ.copy()
    environment.update(overrides)
    return environment


def terminate_process(proc: subprocess.Popen) -> None:
    if proc.poll() is not None:
        return
    if os.name == "nt":
        try:
            subprocess.run(
                ["taskkill", "/PID", str(proc.pid), "/T", "/F"],
                capture_output=True,
                timeout=5,
                check=False,
            )
            return
        except (OSError, subprocess.SubprocessError):
            pass
    try:
        proc.terminate()
        proc.wait(timeout=3)
    except (OSError, subprocess.SubprocessError):
        try:
            proc.kill()
        except OSError:
            pass
