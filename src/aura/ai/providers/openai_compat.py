"""OpenAI-compatible provider (works with llama.cpp server, LM Studio, vLLM, OpenAI, etc.)."""
from __future__ import annotations

import json
from collections.abc import AsyncIterator
from typing import Any

import httpx

from aura.ai.base import ChatMessage, ModelInfo, StreamChunk


class OpenAICompatibleProvider:
    name = "openai_compatible"

    def __init__(self, base_url: str, api_key: str = "", timeout: float = 120.0) -> None:
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key
        self.timeout = timeout

    def _headers(self) -> dict[str, str]:
        h = {"Content-Type": "application/json"}
        if self.api_key:
            h["Authorization"] = f"Bearer {self.api_key}"
        return h

    async def list_models(self) -> list[ModelInfo]:
        url = f"{self.base_url}/models"
        async with httpx.AsyncClient(timeout=30.0) as client:
            r = await client.get(url, headers=self._headers())
            r.raise_for_status()
            data = r.json()
        items = data.get("data", data) if isinstance(data, dict) else data
        out: list[ModelInfo] = []
        if isinstance(items, list):
            for it in items:
                if isinstance(it, dict):
                    mid = str(it.get("id") or it.get("name") or "")
                    if mid:
                        out.append(ModelInfo(id=mid, provider=self.name, label=mid))
        return out

    def _format_messages(self, messages: list[ChatMessage]) -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = []
        for m in messages:
            msg: dict[str, Any] = {"role": m.role, "content": m.content}
            if m.name:
                msg["name"] = m.name
            if m.tool_call_id:
                msg["tool_call_id"] = m.tool_call_id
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
        url = f"{self.base_url}/chat/completions"
        payload: dict[str, Any] = {
            "model": model,
            "messages": self._format_messages(messages),
            "temperature": temperature,
            "stream": stream,
        }
        if tools:
            payload["tools"] = tools
            payload["tool_choice"] = "auto"

        async with httpx.AsyncClient(timeout=self.timeout) as client:
            if not stream:
                r = await client.post(url, headers=self._headers(), json=payload)
                r.raise_for_status()
                data = r.json()
                choice = (data.get("choices") or [{}])[0]
                msg = choice.get("message") or {}
                yield StreamChunk(
                    delta=msg.get("content") or "",
                    done=True,
                    tool_calls=msg.get("tool_calls") or [],
                    raw=data,
                )
                return

            async with client.stream("POST", url, headers=self._headers(), json=payload) as r:
                r.raise_for_status()
                tool_calls_acc: dict[int, dict[str, Any]] = {}
                async for line in r.aiter_lines():
                    if not line or not line.startswith("data:"):
                        continue
                    data_str = line[len("data:"):].strip()
                    if data_str == "[DONE]":
                        break
                    try:
                        evt = json.loads(data_str)
                    except Exception:
                        continue
                    choice = (evt.get("choices") or [{}])[0]
                    delta = choice.get("delta") or {}
                    content = delta.get("content") or ""
                    for tc in delta.get("tool_calls") or []:
                        idx = int(tc.get("index", 0))
                        acc = tool_calls_acc.setdefault(
                            idx, {"id": "", "type": "function", "function": {"name": "", "arguments": ""}}
                        )
                        if tc.get("id"):
                            acc["id"] = tc["id"]
                        fn = tc.get("function") or {}
                        if fn.get("name"):
                            acc["function"]["name"] += fn["name"]
                        if fn.get("arguments"):
                            acc["function"]["arguments"] += fn["arguments"]
                    if content:
                        yield StreamChunk(delta=content, raw=evt)
                    finish = choice.get("finish_reason")
                    if finish:
                        yield StreamChunk(done=True, tool_calls=list(tool_calls_acc.values()), raw=evt)
                        return
                yield StreamChunk(done=True, tool_calls=list(tool_calls_acc.values()))
