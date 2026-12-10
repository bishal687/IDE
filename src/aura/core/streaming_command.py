"""Cancellable streaming command service for agent and terminal execution.

Replaces synchronous subprocess.run with asyncio.create_subprocess_exec so
that long-running commands can stream output in real time, be cancelled
cleanly (process tree termination), and have output size capped.
"""

from __future__ import annotations

import asyncio
import os
import subprocess
import time
from dataclasses import dataclass


@dataclass
class CommandResult:
    """Result of a streaming command execution."""

    command_id: str
    command: str
    exit_code: int | None
    stdout: str
    stderr: str
    duration_ms: int
    timed_out: bool = False
    cancelled: bool = False


class StreamingCommandService:
    """Manages cancellable, streaming subprocess execution."""

    MAX_OUTPUT_BYTES = 2_000_000
    DEFAULT_TIMEOUT = 120

    def __init__(self, cwd: str | None = None) -> None:
        self._cwd = cwd or os.getcwd()
        self._processes: dict[str, asyncio.subprocess.Process] = {}
        self._output_queues: dict[str, asyncio.Queue[str | None]] = {}
        self._results: dict[str, CommandResult] = {}
        self._start_times: dict[str, float] = {}
        self._stdout_buffers: dict[str, list[str]] = {}
        self._stderr_buffers: dict[str, list[str]] = {}
        self._drain_tasks: dict[str, list[asyncio.Task]] = {}
        self._truncated: set[str] = set()

    # -- lifecycle -------------------------------------------------------

    async def start(
        self,
        command: str,
        command_id: str | None = None,
        cwd: str | None = None,
        timeout: int = DEFAULT_TIMEOUT,
        env: dict[str, str] | None = None,
    ) -> str:
        """Start a command and return its id."""
        import uuid

        cid = command_id or uuid.uuid4().hex[:12]
        work_dir = cwd or self._cwd

        if os.name == "nt":
            creationflags = getattr(asyncio, "CREATE_NEW_PROCESS_GROUP", 0)
            proc = await asyncio.create_subprocess_shell(
                command,
                stdin=asyncio.subprocess.DEVNULL,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
                cwd=work_dir,
                env=env,
                creationflags=creationflags,
            )
        else:
            shell = os.environ.get("SHELL", "/bin/sh")
            args = [shell, "-lc", command]
            proc = await asyncio.create_subprocess_exec(
                *args,
                stdin=asyncio.subprocess.DEVNULL,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
                cwd=work_dir,
                env=env,
            )

        self._processes[cid] = proc
        self._output_queues[cid] = asyncio.Queue()
        self._results[cid] = CommandResult(
            command_id=cid,
            command=command,
            exit_code=None,
            stdout="",
            stderr="",
            duration_ms=0,
        )
        self._start_times[cid] = time.monotonic()
        self._stdout_buffers[cid] = []
        self._stderr_buffers[cid] = []
        self._truncated.discard(cid)
        self._drain_tasks[cid] = [
            asyncio.create_task(self._drain_stream(cid, proc.stdout, "stdout")),
            asyncio.create_task(self._drain_stream(cid, proc.stderr, "stderr")),
        ]

        asyncio.create_task(self._monitor(cid, proc, timeout))

        return cid

    async def _drain_stream(
        self, cid: str, stream: asyncio.StreamReader | None, stream_name: str
    ) -> None:
        if stream is None:
            return
        queue = self._output_queues[cid]
        buffer = self._stdout_buffers[cid] if stream_name == "stdout" else self._stderr_buffers[cid]
        try:
            while True:
                line = await stream.readline()
                if not line:
                    break
                text = line.decode("utf-8", errors="replace")
                current = len("".join(self._stdout_buffers[cid])) + len(
                    "".join(self._stderr_buffers[cid])
                )
                if current + len(text) > self.MAX_OUTPUT_BYTES:
                    if cid not in self._truncated:
                        buffer.append("\n[output truncated]\n")
                        self._truncated.add(cid)
                    break
                buffer.append(text)
                await queue.put(text)
        except Exception:
            pass

    async def _monitor(self, cid: str, proc: asyncio.subprocess.Process, timeout: int) -> None:
        try:
            try:
                await asyncio.wait_for(proc.wait(), timeout=timeout)
            except TimeoutError:
                await self._terminate_process(proc)
                self._results[cid].timed_out = True

            drain_tasks = self._drain_tasks.pop(cid, [])
            if drain_tasks:
                await asyncio.gather(*drain_tasks, return_exceptions=True)

            exit_code = proc.returncode
            result = self._results[cid]
            result.exit_code = exit_code
            result.stdout = "".join(self._stdout_buffers[cid])[-self.MAX_OUTPUT_BYTES:]
            result.stderr = "".join(self._stderr_buffers[cid])[-self.MAX_OUTPUT_BYTES:]
            result.duration_ms = int((time.monotonic() - self._start_times[cid]) * 1000)
        except Exception as exc:
            result = self._results[cid]
            result.exit_code = -1
            result.stderr = str(exc)
            result.duration_ms = int(
                (time.monotonic() - self._start_times.get(cid, 0)) * 1000
            )
        finally:
            await self._output_queues[cid].put(None)
            self._processes.pop(cid, None)
            self._truncated.discard(cid)

    async def _terminate_process(self, proc: asyncio.subprocess.Process) -> None:
        try:
            if os.name == "nt":
                await asyncio.to_thread(
                    subprocess.run,
                    ["taskkill", "/PID", str(proc.pid), "/T", "/F"],
                    capture_output=True,
                    timeout=5,
                )
            else:
                proc.terminate()
            await asyncio.wait_for(proc.wait(), timeout=5)
        except Exception:
            try:
                proc.kill()
                await asyncio.wait_for(proc.wait(), timeout=5)
            except Exception:
                pass

    # -- consumption -----------------------------------------------------

    async def stream_output(self, command_id: str) -> str | None:
        """Yield output chunks for a command.

        Returns None when the stream is closed.
        """
        queue = self._output_queues.get(command_id)
        if queue is None:
            return None
        chunk = await queue.get()
        return chunk

    def is_running(self, command_id: str) -> bool:
        """Return True if the command is still running."""
        return command_id in self._processes

    async def cancel(self, command_id: str) -> bool:
        """Cancel a running command. Terminates the process tree."""
        proc = self._processes.get(command_id)
        if proc is None:
            return False
        await self._terminate_process(proc)
        result = self._results.get(command_id)
        if result is not None:
            result.cancelled = True
            result.exit_code = proc.returncode
            result.stdout = "".join(self._stdout_buffers.get(command_id, []))[
                -self.MAX_OUTPUT_BYTES :
            ]
            result.stderr = "".join(self._stderr_buffers.get(command_id, []))[
                -self.MAX_OUTPUT_BYTES :
            ]
            result.duration_ms = int(
                (time.monotonic() - self._start_times.get(command_id, 0)) * 1000
            )
        return True

    def get_result(self, command_id: str) -> CommandResult | None:
        """Return the final result for a command, or None if unknown."""
        return self._results.get(command_id)

    def get_output_so_far(self, command_id: str) -> str:
        """Return stdout+stderr captured so far (for live display)."""
        stdout = "".join(self._stdout_buffers.get(command_id, []))
        stderr = "".join(self._stderr_buffers.get(command_id, []))
        combined = stdout + stderr
        return combined[-self.MAX_OUTPUT_BYTES:]

    def get_cwd(self) -> str:
        return self._cwd

    def set_cwd(self, path: str) -> None:
        self._cwd = path