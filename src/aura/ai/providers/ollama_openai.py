"""Ollama OpenAI-compatible endpoint adapter.

Kilo's local-Ollama integration and many coding-agent tool flows use the
OpenAI-compatible `/v1` surface. This adapter keeps Kali's existing native
`/api/chat` provider intact while enabling the `/v1/chat/completions` path.
"""
from __future__ import annotations

import json
from collections.abc import AsyncIterator
from typing import Any

import httpx

from aura.ai.base import ChatMessage, ModelInfo, StreamChunk


def _normalize_v1_base_url(base_url: str) -> str:
    url = (base_url or "http://127.0.0.1:11434").strip().rstrip("/")
    if url.endswith("/v1"):
        return url
    return url + "/v1"


class OllamaOpenAICompatProvider:
    name = "ollama_compat"

    def __init__(self, base_url: str = "http://127.0.0.1:11434", timeout: float = 120.0) -> None:
        self.base_url = _normalize_v1_base_url(base_url)
        self.timeout = timeout

    def _headers(self) -> dict[str, str]:
        # Local Ollama does not require a key; some OpenAI-compatible clients expect one.
        return {"Authorization": "Bearer ollama", "Content-Type": "application/json"}

    async def list_models(self) -> list[ModelInfo]:
        async with httpx.AsyncClient(timeout=30.0) as client:
            r = await client.get(f"{self.base_url}/models", headers=self._headers())
            r.raise_for_status()
            data = r.json()
        out: list[ModelInfo] = []
        for m in data.get("data", []):
            model_id = str(m.get("id") or "")
            if model_id:
                out.append(ModelInfo(id=model_id, provider="ollama", label=model_id))
        return out

    def _format_messages(self, messages: list[ChatMessage]) -> list[dict[str, Any]]:
        formatted: list[dict[str, Any]] = []
        for m in messages:
            msg: dict[str, Any] = {"role": m.role, "content": m.content}
            if m.name:
                msg["name"] = m.name
            if m.tool_call_id:
                msg["tool_call_id"] = m.tool_call_id
            if m.tool_calls:
                # OpenAI expects arguments as a JSON string.
                fixed_calls = []
                for tc in m.tool_calls:
                    fn = dict(tc.get("function") or {})
                    args = fn.get("arguments")
                    if isinstance(args, dict):
                        fn["arguments"] = json.dumps(args, ensure_ascii=False)
                    fixed_calls.append({**tc, "function": fn})
                msg["tool_calls"] = fixed_calls
            formatted.append(msg)
        return formatted

    async def chat(
        self,
        messages: list[ChatMessage],
        *,
        model: str,
        temperature: float = 0.2,
        tools: list[dict[str, Any]] | None = None,
        stream: bool = True,
        options: dict[str, Any] | None = None,
        keep_alive: str | int | None = None,
    ) -> AsyncIterator[StreamChunk]:
        payload: dict[str, Any] = {
            "model": model,
            "messages": self._format_messages(messages),
            "temperature": temperature,
            "stream": stream,
        }
        if options and isinstance(options.get("num_predict"), int) and options["num_predict"] > 0:
            payload["max_tokens"] = options["num_predict"]
        if tools:
            payload["tools"] = tools
            payload["tool_choice"] = "auto"
        if stream:
            payload["stream_options"] = {"include_usage": True}
        url = f"{self.base_url}/chat/completions"
        async with httpx.AsyncClient(timeout=self.timeout) as client:
            if not stream:
                r = await client.post(url, json=payload, headers=self._headers())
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
            async with client.stream("POST", url, json=payload, headers=self._headers()) as r:
                r.raise_for_status()
                tool_calls_acc: dict[int, dict[str, Any]] = {}
                last_evt: dict[str, Any] = {}
                emitted_done = False
                async for line in r.aiter_lines():
                    if not line or not line.startswith("data:"):
                        continue
                    raw = line[5:].strip()
                    if raw == "[DONE]":
                        if not emitted_done:
                            ordered = [tool_calls_acc[k] for k in sorted(tool_calls_acc)]
                            yield StreamChunk(done=True, tool_calls=ordered, raw=last_evt)
                            emitted_done = True
                        return
                    try:
                        evt = json.loads(raw)
                    except Exception:
                        continue
                    last_evt = evt
                    choice = (evt.get("choices") or [{}])[0]
                    delta_obj = choice.get("delta") or {}
                    delta = delta_obj.get("content") or ""
                    for tc in delta_obj.get("tool_calls") or []:
                        if not isinstance(tc, dict):
                            continue
                        idx = int(tc.get("index", len(tool_calls_acc)))
                        acc = tool_calls_acc.setdefault(
                            idx,
                            {"id": "", "type": "function", "function": {"name": "", "arguments": ""}},
                        )
                        if tc.get("id"):
                            acc["id"] = str(tc["id"])
                        fn = tc.get("function") or {}
                        if fn.get("name"):
                            acc["function"]["name"] += str(fn["name"])
                        if fn.get("arguments"):
                            acc["function"]["arguments"] += str(fn["arguments"])
                    finish = choice.get("finish_reason")
                    if delta:
                        yield StreamChunk(delta=delta, done=False, raw=evt)
                    if finish:
                        ordered = [tool_calls_acc[k] for k in sorted(tool_calls_acc)]
                        yield StreamChunk(done=True, tool_calls=ordered, raw=evt)
                        emitted_done = True
                if not emitted_done:
                    ordered = [tool_calls_acc[k] for k in sorted(tool_calls_acc)]
                    yield StreamChunk(done=True, tool_calls=ordered, raw=last_evt)

