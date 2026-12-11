"""Opt-in/local-or-mocked validation for coding-agent tool-calling capability.

This does NOT claim a model is agent-compatible from a normal chat response.
"""
from __future__ import annotations

import asyncio
import json
from dataclasses import asdict, dataclass
from typing import Any

from aura.ai.base import ChatMessage


@dataclass
class ToolCallValidationResult:
    ok: bool = False
    model: str = ""
    provider: str = ""
    saw_tool_call: bool = False
    tool_name: str = ""
    arguments_valid: bool = False
    final_text: str = ""
    error: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _tool_schema() -> list[dict[str, Any]]:
    return [{
        "type": "function",
        "function": {
            "name": "read_file",
            "description": "Read a text file from the workspace.",
            "parameters": {
                "type": "object",
                "properties": {"path": {"type": "string"}},
                "required": ["path"],
            },
        },
    }]


async def validate_tool_call(model_manager: Any, *, model: str | None = None) -> ToolCallValidationResult:
    result = ToolCallValidationResult(model=model or "")
    try:
        provider_cfg = model_manager._provider_config()
        result.provider = provider_cfg.provider
        result.model = model or provider_cfg.model
    except Exception:
        result.model = model or ""

    messages = [
        ChatMessage(role="system", content="You are a coding agent. Use tools when needed."),
        ChatMessage(role="user", content="Call the read_file tool for path 'README.md'. Do not answer in plain text."),
    ]
    tool_calls: list[dict[str, Any]] = []
    text_parts: list[str] = []
    try:
        async for chunk in model_manager.chat(messages, model=result.model or None, tools=_tool_schema(), stream=True):
            if chunk.delta:
                text_parts.append(chunk.delta)
            if chunk.tool_calls:
                tool_calls = chunk.tool_calls
            if chunk.error:
                result.error = str(chunk.error)
                return result
    except Exception as exc:
        result.error = f"{type(exc).__name__}: {exc}"
        return result

    result.final_text = "".join(text_parts).strip()
    if not tool_calls:
        result.error = "Model did not emit a tool call."
        return result
    call = tool_calls[0] if isinstance(tool_calls[0], dict) else {}
    fn = call.get("function") or {}
    name = str(fn.get("name") or "")
    args = fn.get("arguments")
    if isinstance(args, str):
        try:
            args = json.loads(args)
        except Exception:
            args = None
    result.saw_tool_call = True
    result.tool_name = name
    result.arguments_valid = (
        name == "read_file"
        and isinstance(args, dict)
        and isinstance(args.get("path"), str)
        and bool(args.get("path"))
    )
    result.ok = result.arguments_valid
    if not result.ok:
        result.error = f"Invalid tool call: name={name!r} args={args!r}"
    return result


def validate_tool_call_sync(model_manager: Any, *, model: str | None = None) -> ToolCallValidationResult:
    return asyncio.run(validate_tool_call(model_manager, model=model))
