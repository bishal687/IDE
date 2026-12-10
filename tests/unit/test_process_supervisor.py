"""Tests for supervised local process execution."""
from __future__ import annotations

import sys
import tempfile
import time
from pathlib import Path

from aura.core.process_supervisor import ProcessSupervisor


def test_process_supervisor_streams_and_reports_exit() -> None:
    supervisor = ProcessSupervisor()
    output: list[str] = []
    finished: list[object] = []
    with tempfile.TemporaryDirectory() as root:
        session = supervisor.start(
            f'"{sys.executable}" -c "print(\'ok\')"',
            cwd=root,
            on_output=lambda _sid, _stream, text: output.append(text),
            on_finished=lambda item: finished.append(item),
        )
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline and session.finished_at is None:
            time.sleep(0.02)

    assert session.exit_code == 0
    assert "".join(output).strip() == "ok"
    assert len(finished) == 1


def test_process_supervisor_cancellation_and_history() -> None:
    supervisor = ProcessSupervisor()
    with tempfile.TemporaryDirectory() as root:
        session = supervisor.start(
            f'"{sys.executable}" -c "import time; time.sleep(10)"',
            cwd=root,
        )
        time.sleep(0.1)
        assert supervisor.stop(session.id) is True
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline and session.finished_at is None:
            time.sleep(0.02)

    assert session.cancelled is True
    assert supervisor.history()[0]["id"] == session.id
