"""Token usage extraction from provider payloads.

Every provider puts usage in ``StreamChunk.raw`` and nothing used to read it. This module
normalises the three shapes we know about and reports honestly when a provider supplied
nothing: ``source`` is ``"provider"`` when counts came from the API, ``"estimated"`` when
we had to approximate, and ``None`` when we have no basis at all.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Literal

UsageSource = Literal["provider", "estimated"]


@dataclass
class TokenUsage:
    input_tokens: int = 0
    output_tokens: int = 0
    cached_tokens: int = 0
    reasoning_tokens: int = 0
    source: UsageSource | None = None

    @property
    def total_tokens(self) -> int:
        return self.input_tokens + self.output_tokens

    def is_empty(self) -> bool:
        return self.source is None and self.total_tokens == 0


def _as_int(value: Any) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return 0


def from_openai(raw: dict[str, Any] | None) -> TokenUsage | None:
    """OpenAI / Groq / Gemini-OpenAI-compat / Ollama-Cloud-v1 / OpenRouter."""
    if not raw:
        return None
    usage = raw.get("usage")
    if not isinstance(usage, dict):
        return None
    details = usage.get("prompt_tokens_details") or {}
    completion_details = usage.get("completion_tokens_details") or {}
    return TokenUsage(
        input_tokens=_as_int(usage.get("prompt_tokens")),
        output_tokens=_as_int(usage.get("completion_tokens")),
        cached_tokens=_as_int(details.get("cached_tokens")) if isinstance(details, dict) else 0,
        reasoning_tokens=(
            _as_int(completion_details.get("reasoning_tokens"))
            if isinstance(completion_details, dict)
            else 0
        ),
        source="provider",
    )


def from_ollama(raw: dict[str, Any] | None) -> TokenUsage | None:
    """Native Ollama /api/chat, which reports counts only on the final message."""
    if not raw:
        return None
    if "prompt_eval_count" not in raw and "eval_count" not in raw:
        return None
    return TokenUsage(
        input_tokens=_as_int(raw.get("prompt_eval_count")),
        output_tokens=_as_int(raw.get("eval_count")),
        source="provider",
    )


def from_anthropic(raw: dict[str, Any] | None) -> TokenUsage | None:
    """Anthropic /v1/messages."""
    if not raw:
        return None
    usage = raw.get("usage")
    if not isinstance(usage, dict):
        return None
    return TokenUsage(
        input_tokens=_as_int(usage.get("input_tokens")),
        output_tokens=_as_int(usage.get("output_tokens")),
        cached_tokens=_as_int(usage.get("cache_read_input_tokens")),
        source="provider",
    )


def extract(raw: dict[str, Any] | None, provider: str) -> TokenUsage | None:
    """Try each parser; the payload shape is self-describing so order rarely matters."""
    if not raw:
        return None
    parsers = (from_openai, from_ollama, from_anthropic)
    if provider == "ollama":
        parsers = (from_ollama, from_openai, from_anthropic)
    elif provider == "anthropic":
        parsers = (from_anthropic, from_openai, from_ollama)
    for parser in parsers:
        found = parser(raw)
        if found is not None:
            return found
    return None


def estimate_from_text(text: str) -> int:
    """Rough token count for when a provider gives us nothing.

    ~4 characters per token is the standard English/code heuristic. This is always
    labelled ``estimated`` upstream; it is never presented as an exact count.
    """
    if not text:
        return 0
    return max(1, round(len(text) / 4))
