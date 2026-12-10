"""Anthropic-compatible provider adapter."""
from __future__ import annotations

import json
from collections.abc import AsyncIterator
from typing import Any

import httpx

from aura.ai.base import ChatMessage, ModelInfo, StreamChunk


class AnthropicProvider:
    name = "anthropic"

    def __init__(self, base_url: str = "https://api.anthropic.com", api_key: str = "", timeout: float = 120.0) -> None:
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key
        self.timeout = timeout

    def _headers(self) -> dict[str, str]:
        return {
            "x-api-key": self.api_key,
            "anthropic-version": "2023-06-01",
            "content-type": "application/json",
        }

    async def list_models(self) -> list[ModelInfo]:
        # Anthropic has no simple public models list in all setups; return configured/common empty.
        return []

    def _format(self, messages: list[ChatMessage]) -> tuple[str, list[dict[str, Any]]]:
        system_parts = []
        out = []
        for m in messages:
            if m.role == "system":
                system_parts.append(m.content)
                continue
            role = "assistant" if m.role == "assistant" else "user"
            content: Any = m.content
            if m.role == "tool":
                out.append(
                    {
                        "role": "user",
                        "content": [
                            {
                                "type": "tool_result",
                                "tool_use_id": m.tool_call_id,
                                "content": m.content,
                            }
                        ],
                    }
                )
                continue
            if m.tool_calls and m.role == "assistant":
                blocks = []
                if m.content:
                    blocks.append({"type": "text", "text": m.content})
                for tc in m.tool_calls:
                    fn = tc.get("function", {})
                    args = fn.get("arguments", "{}")
                    try:
                        inp = json.loads(args) if isinstance(args, str) else args
                    except Exception:
                        inp = {"raw": args}
                    blocks.append(
                        {
                            "type": "tool_use",
                            "id": tc.get("id", ""),
                            "name": fn.get("name", ""),
                            "input": inp,
                        }
                    )
                content = blocks
            out.append({"role": role, "content": content})
        return "\n\n".join(system_parts), out

    async def chat(
        self,
        messages: list[ChatMessage],
        *,
        model: str,
        temperature: float = 0.2,
        tools: list[dict[str, Any]] | None = None,
        stream: bool = True,
    ) -> AsyncIterator[StreamChunk]:
        system, msgs = self._format(messages)
        payload: dict[str, Any] = {
            "model": model,
            "messages": msgs,
            "max_tokens": 4096,
            "temperature": temperature,
            "stream": stream,
        }
        if system:
            payload["system"] = system
        if tools:
            anthropic_tools = []
            for t in tools:
                fn = t.get("function", {})
                anthropic_tools.append({
                    "name": fn.get("name"),
                    "description": fn.get("description", ""),
                    "input_schema": fn.get("parameters", {"type": "object", "properties": {}}),
                })
            payload["tools"] = anthropic_tools

        url = f"{self.base_url}/v1/messages"
        async with httpx.AsyncClient(timeout=self.timeout) as client:
            if not stream:
                r = await client.post(url, headers=self._headers(), json=payload)
                r.raise_for_status()
                data = r.json()
                text = ""
                tcs = []
                for b in data.get("content", []):
                    if b.get("type") == "text":
                        text += b.get("text", "")
                    elif b.get("type") == "tool_use":
                        tcs.append(
                            {
                                "id": b.get("id"),
                                "type": "function",
                                "function": {
                                    "name": b.get("name"),
                                    "arguments": json.dumps(b.get("input", {})),
                                },
                            }
                        )
                yield StreamChunk(delta=text, done=True, tool_calls=tcs, raw=data)
                return

            async with client.stream("POST", url, headers=self._headers(), json=payload) as r:
                r.raise_for_status()
                current_tool: dict[str, Any] | None = None
                tool_calls: list[dict[str, Any]] = []
                async for line in r.aiter_lines():
                    if not line.startswith("data:"):
                        continue
                    raw = line[len("data:"):].strip()
                    if not raw or raw == "[DONE]":
                        continue
                    try:
                        evt = json.loads(raw)
                    except Exception:
                        continue
                    et = evt.get("type")
                    if et == "content_block_start":
                        b = evt.get("content_block", {})
                        if b.get("type") == "tool_use":
                            current_tool = {
                                "id": b.get("id", ""),
                                "type": "function",
                                "function": {"name": b.get("name", ""), "arguments": ""},
                            }
                    elif et == "content_block_delta":
                        d = evt.get("delta", {})
                        if d.get("type") == "text_delta":
                            yield StreamChunk(delta=d.get("text", ""), raw=evt)
                        elif d.get("type") == "input_json_delta" and current_tool:
                            current_tool["function"]["arguments"] += d.get("partial_json", "")
                    elif et == "content_block_stop":
                        if current_tool:
                            tool_calls.append(current_tool)
                            current_tool = None
                    elif et == "message_stop":
                        yield StreamChunk(done=True, tool_calls=tool_calls, raw=evt)
                        return
                yield StreamChunk(done=True, tool_calls=tool_calls)
