"""Tests for cancellable streaming command execution."""
from __future__ import annotations

import asyncio
import sys
from pathlib import Path

from aura.core.streaming_command import StreamingCommandService


def _python_command(file: Path) -> str:
    return f'"{sys.executable}" "{file}"'


def test_streaming_command_captures_stdout_and_exit_code() -> None:
    import tempfile

    with tempfile.TemporaryDirectory() as temp_dir:
        script = Path(temp_dir) / "stream.py"
        script.write_text("print('stream-ok')\n", encoding="utf-8")

        async def run() -> None:
            service = StreamingCommandService()
            cid = await service.start(_python_command(script))

            chunks: list[str] = []
            while True:
                chunk = await service.stream_output(cid)
                if chunk is None:
                    break
                chunks.append(chunk)

            result = service.get_result(cid)
            assert result is not None
            assert result.exit_code == 0
            assert result.stdout.strip() == "stream-ok"
            assert "".join(chunks).strip() == "stream-ok"

        asyncio.run(run())


def test_streaming_command_timeout_is_reported(tmp_path: Path) -> None:
    script = tmp_path / "timeout.py"
    script.write_text("import time;time.sleep(5);print('late')\n", encoding="utf-8")

    async def run() -> None:
        service = StreamingCommandService()
        cid = await service.start(_python_command(script), timeout=0.1)
        while await service.stream_output(cid) is not None:
            pass
        result = service.get_result(cid)
        assert result is not None
        assert result.timed_out is True
        assert result.exit_code is not None

    asyncio.run(run())


def test_streaming_command_cancel_is_reported(tmp_path: Path) -> None:
    script = tmp_path / "cancel.py"
    script.write_text(
        "import time;print('started',flush=True);time.sleep(5)\n",
        encoding="utf-8",
    )

    async def run() -> None:
        service = StreamingCommandService()
        cid = await service.start(_python_command(script))
        await asyncio.sleep(0.1)

        assert await service.cancel(cid) is True
        while await service.stream_output(cid) is not None:
            pass

        result = service.get_result(cid)
        assert result is not None
        assert result.cancelled is True
        assert result.stdout.startswith("started")

    asyncio.run(run())
