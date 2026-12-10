from __future__ import annotations

import asyncio

import httpx
import pytest

from aura.ai.base import ChatMessage
from aura.ai.model_manager import ModelConnectionError, ModelManager
from aura.core.config import AppConfig


def test_ollama_connection_error_explains_how_to_recover() -> None:
    manager = ModelManager(AppConfig())

    class UnavailableProvider:
        async def chat(self, *_args, **_kwargs):
            if False:
                yield
            raise httpx.ConnectError("All connection attempts failed")

    manager.get_provider = lambda: UnavailableProvider()

    async def consume() -> None:
        async for _chunk in manager.chat([ChatMessage(role="user", content="hello")]):
            pass

    with pytest.raises(ModelConnectionError) as error:
        asyncio.run(consume())

    message = str(error.value)
    assert "127.0.0.1:11434" in message
    assert "ollama serve" in message


def test_role_model_falls_back_to_active_model() -> None:
    config = AppConfig(ai={"provider": "ollama", "model_name": "qwen2.5-coder:7b", "role_coding_agent": ""})
    mm = ModelManager(config)
    assert mm.get_model("coding_agent") == "qwen2.5-coder:7b"


def test_role_model_uses_configured_role() -> None:
    config = AppConfig(ai={
        "provider": "ollama",
        "model_name": "qwen2.5-coder:3b",
        "role_coding_agent": "qwen3-coder:30b",
        "role_fast_assistant": "llama3.2:3b",
    })
    mm = ModelManager(config)
    assert mm.get_model("coding_agent") == "qwen3-coder:30b"
    assert mm.get_model("fast_assistant") == "llama3.2:3b"
    assert mm.get_model("code_review") == "qwen2.5-coder:3b"

