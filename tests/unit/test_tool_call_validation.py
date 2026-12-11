from __future__ import annotations

import asyncio

from aura.ai.tool_call_validation import validate_tool_call


class FakeManager:
    def _provider_config(self):
        return type("C", (), {"provider": "ollama", "model": "qwen2.5-coder:7b"})()

    async def chat(self, messages, model=None, tools=None, stream=True, role=""):
        chunk = {
            "delta": "",
            "tool_calls": [{"function": {"name": "read_file", "arguments": '{"path":"README.md"}'}}],
            "error": "",
            "done": True,
        }
        yield type("Chunk", (), chunk)()


class NoToolManager(FakeManager):
    async def chat(self, messages, model=None, tools=None, stream=True, role=""):
        yield type("Chunk", (), {"delta": "ok", "tool_calls": [], "error": "", "done": True})()


def test_validate_tool_call_accepts_valid_tool_call() -> None:
    res = asyncio.run(validate_tool_call(FakeManager()))
    assert res.ok is True
    assert res.saw_tool_call is True
    assert res.tool_name == "read_file"


def test_validate_tool_call_rejects_missing_tool_call() -> None:
    res = asyncio.run(validate_tool_call(NoToolManager()))
    assert res.ok is False
    assert res.saw_tool_call is False
