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
            if m.name:
                msg["name"] = m.name
            if m.tool_call_id:
                msg["tool_call_id"] = m.tool_call_id
            if m.tool_calls:
                msg["tool_calls"] = m.tool_calls
            out.append(msg)
        return out

    async def show_model(self, model: str) -> dict[str, Any]:
        async with httpx.AsyncClient(timeout=30.0) as client:
            r = await client.post(f"{self.base_url}/api/show", json={"model": model})
            r.raise_for_status()
            data = r.json()
        return data if isinstance(data, dict) else {}

    async def embed(self, model: str, inputs: str | list[str]) -> list[list[float]]:
        async with httpx.AsyncClient(timeout=60.0) as client:
            r = await client.post(
                f"{self.base_url}/api/embed",
                json={"model": model, "input": inputs},
            )
            r.raise_for_status()
            data = r.json()
        embeddings = data.get("embeddings") if isinstance(data, dict) else None
        return embeddings if isinstance(embeddings, list) else []

    @staticmethod
    def _split_think_tags(chunk_text: str, state: dict[str, Any]) -> tuple[str, str]:
        """Incrementally separate `<think>...</think>` blocks from visible assistant text."""
        if not chunk_text:
            return "", ""
        buf = state["buf"] + chunk_text
        state["buf"] = ""
        visible: list[str] = []
        thought: list[str] = []
        open_tag = "<think>"
        close_tag = "</think>"

        while buf:
            if state["in_think"]:
                idx = buf.find(close_tag)
                if idx != -1:
                    thought.append(buf[:idx])
                    buf = buf[idx + len(close_tag) :]
                    state["in_think"] = False
                    continue
                # Hold trailing characters that might be a partial `</think>` tag.
                keep = _partial_suffix_len(buf, close_tag)
                if keep:
                    thought.append(buf[:-keep])
                    state["buf"] = buf[-keep:]
                else:
                    thought.append(buf)
                break
            idx = buf.find(open_tag)
            if idx != -1:
                visible.append(buf[:idx])
                buf = buf[idx + len(open_tag) :]
                state["in_think"] = True
                continue
            keep = _partial_suffix_len(buf, open_tag)
            if keep:
                visible.append(buf[:-keep])
                state["buf"] = buf[-keep:]
            else:
                visible.append(buf)
            break

        return "".join(visible), "".join(thought)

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
        merged_options: dict[str, Any] = {"temperature": temperature}
        if options:
            for key, value in options.items():
                if value is not None:
                    merged_options[key] = value
        payload: dict[str, Any] = {
            "model": model,
            "messages": self._format_messages(messages),
            "stream": stream,
            "options": merged_options,
        }
        if keep_alive is not None:
            payload["keep_alive"] = keep_alive
        if tools:
            payload["tools"] = tools
        url = f"{self.base_url}/api/chat"
        think_state: dict[str, Any] = {"in_think": False, "buf": ""}
        async with httpx.AsyncClient(timeout=self.timeout) as client:
            if not stream:
                r = await client.post(url, json=payload)
                r.raise_for_status()
                data = r.json()
                msg = data.get("message") or {}
                raw_content = msg.get("content") or ""
                visible, inline_think = self._split_think_tags(raw_content, think_state)
                if think_state["buf"]:
                    if think_state["in_think"]:
                        inline_think += think_state["buf"]
                    else:
                        visible += think_state["buf"]
                thinking = (msg.get("thinking") or "") + inline_think
                yield StreamChunk(
                    delta=visible,
                    done=True,
                    tool_calls=msg.get("tool_calls") or [],
                    raw=data,
                    thinking=thinking,
                    prompt_tokens=int(data.get("prompt_eval_count") or 0),
                    eval_tokens=int(data.get("eval_count") or 0),
                )
                return
            accumulated_tool_calls: list[dict[str, Any]] = []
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
                    raw_delta = msg.get("content") or ""
                    visible, inline_think = self._split_think_tags(raw_delta, think_state)
                    native_think = msg.get("thinking") or ""
                    thinking = native_think + inline_think
                    tcs = msg.get("tool_calls") or []
                    if tcs:
                        accumulated_tool_calls.extend(tcs)
                    done = bool(evt.get("done"))
                    if done and think_state["buf"]:
                        if think_state["in_think"]:
                            thinking += think_state["buf"]
                        else:
                            visible += think_state["buf"]
                        think_state["buf"] = ""
                    prompt_tokens = int(evt.get("prompt_eval_count") or 0) if done else 0
                    eval_tokens = int(evt.get("eval_count") or 0) if done else 0
                    if visible or thinking or tcs or done:
                        yield StreamChunk(
                            delta=visible,
                            done=done,
                            tool_calls=accumulated_tool_calls if done else tcs,
                            raw=evt,
                            thinking=thinking,
                            prompt_tokens=prompt_tokens,
                            eval_tokens=eval_tokens,
                        )
                    if done:
                        return


def _partial_suffix_len(text: str, tag: str) -> int:
    max_check = min(len(text), len(tag) - 1)
    for k in range(max_check, 0, -1):
        if tag.startswith(text[-k:]):
            return k
    return 0

