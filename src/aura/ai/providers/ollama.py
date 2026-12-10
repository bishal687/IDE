"""Ollama provider adapter."""
from __future__ import annotations

import json
from collections.abc import AsyncIterator
from typing import Any

import httpx

from aura.ai.base import ChatMessage, ModelInfo, StreamChunk


class OllamaProvider:
    name = "ollama"

    def __init__(self, base_url: str = "http://127.0.0.1:11434", timeout: float = 120.0) -> None:
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout

    async def list_models(self) -> list[ModelInfo]:
        async with httpx.AsyncClient(timeout=30.0) as client:
            r = await client.get(f"{self.base_url}/api/tags")
            r.raise_for_status()
            data = r.json()
        out = []
        for m in data.get("models", []):
            name = str(m.get("name") or m.get("model") or "")
            if name:
                out.append(ModelInfo(id=name, provider=self.name, label=name))
        return out

    def _format_messages(self, messages: list[ChatMessage]) -> list[dict[str, Any]]:
        out = []
        for m in messages:
            msg: dict[str, Any] = {"role": m.role, "content": m.content}
            if m.tool_calls:
                msg["tool_calls"] = m.tool_calls
            out.append(msg)
        return out

    async def chat(
        self,
        messages: list[ChatMessage],
        *,
        model: str,
        temperature: float = 0.2,
        tools: list[dict[str, Any]] | None = None,
        stream: bool = True,
    ) -> AsyncIterator[StreamChunk]:
        payload: dict[str, Any] = {
            "model": model,
            "messages": self._format_messages(messages),
            "stream": stream,
            "options": {"temperature": temperature},
        }
        if tools:
            payload["tools"] = tools
        url = f"{self.base_url}/api/chat"
        async with httpx.AsyncClient(timeout=self.timeout) as client:
            if not stream:
                r = await client.post(url, json=payload)
                r.raise_for_status()
                data = r.json()
                msg = data.get("message") or {}
                yield StreamChunk(
                    delta=msg.get("content") or "",
                    done=True,
                    tool_calls=msg.get("tool_calls") or [],
                    raw=data,
                )
                return
            async with client.stream("POST", url, json=payload) as r:
                r.raise_for_status()
                async for line in r.aiter_lines():
                    if not line:
                        continue
                    try:
                        evt = json.loads(line)
                    except Exception:
                        continue
                    msg = evt.get("message") or {}
                    delta = msg.get("content") or ""
                    tcs = msg.get("tool_calls") or []
                    done = bool(evt.get("done"))
                    if delta or tcs or done:
                        yield StreamChunk(delta=delta, done=done, tool_calls=tcs, raw=evt)
                    if done:
                        return
