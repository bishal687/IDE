"""Token usage accounting around the model manager.

``UsageTracker.chat()`` is a drop-in replacement for ``ModelManager.chat()``: it forwards
every chunk untouched and, when the stream ends, extracts usage from the provider payload,
prices it, and writes one row.

Two honesty rules, both tested:
  * ``estimated_cost`` is ``None`` when the model has no known price. It is never 0.0.
  * ``source`` is ``"estimated"`` when the provider gave us no counts and we had to
    approximate from text length.
"""
from __future__ import annotations

from collections.abc import AsyncIterator
from typing import Any

from aura.ai.base import ChatMessage, StreamChunk
from aura.ai.pricing import estimate_cost
from aura.ai.usage import TokenUsage, estimate_from_text, extract
from aura.storage.db import Storage, UsageRecord


class UsageTracker:
    """Wraps a model manager and records usage for every completed request."""

    def __init__(
        self,
        model_manager: Any,
        storage: Storage,
        *,
        session_id: str = "",
        project_id: str = "",
        budget_usd: float | None = None,
    ) -> None:
        self._mm = model_manager
        self._storage = storage
        self.session_id = session_id
        self.project_id = project_id
        self.budget_usd = budget_usd

    def bind(self, *, session_id: str | None = None, project_id: str | None = None) -> None:
        if session_id is not None:
            self.session_id = session_id
        if project_id is not None:
            self.project_id = project_id

    def get_model(self, role: str = "") -> str:
        getter = getattr(self._mm, "get_model", None)
        if callable(getter):
            try:
                return getter(role)
            except TypeError:
                return getter()
        return ""

    async def chat(
        self,
        messages: list[ChatMessage],
        *,
        model: str | None = None,
        temperature: float | None = None,
        tools: list[dict[str, Any]] | None = None,
        stream: bool = True,
        role: str = "",
    ) -> AsyncIterator[StreamChunk]:
        resolved_model = model or self.get_model(role)
        provider_name = self._provider_name()
        collected_text: list[str] = []
        last_raw: dict[str, Any] | None = None

        async for chunk in self._mm.chat(
            messages, model=resolved_model, temperature=temperature, tools=tools, stream=stream
        ):
            if chunk.delta:
                collected_text.append(chunk.delta)
            if chunk.raw:
                last_raw = chunk.raw
            if chunk.done:
                self._record(resolved_model, provider_name, messages, collected_text, last_raw)
            yield chunk

    def _provider_name(self) -> str:
        try:
            return str(self._mm._provider_config().provider)
        except Exception:
            return "unknown"

    def _record(
        self,
        model: str,
        provider: str,
        messages: list[ChatMessage],
        output_parts: list[str],
        raw: dict[str, Any] | None,
    ) -> None:
        usage = extract(raw, provider)
        if usage is None:
            # Provider told us nothing. Estimate and label it as such.
            prompt_text = "".join(
                m.content for m in messages if isinstance(getattr(m, "content", None), str)
            )
            usage = TokenUsage(
                input_tokens=estimate_from_text(prompt_text),
                output_tokens=estimate_from_text("".join(output_parts)),
                source="estimated",
            )
        if usage.is_empty():
            return

        cost = estimate_cost(
            model,
            usage.input_tokens,
            usage.output_tokens,
            usage.cached_tokens,
            provider=provider,
        )
        self._storage.record_usage(
            UsageRecord(
                provider=provider,
                model=model,
                input_tokens=usage.input_tokens,
                output_tokens=usage.output_tokens,
                cached_tokens=usage.cached_tokens,
                reasoning_tokens=usage.reasoning_tokens,
                source=usage.source or "estimated",
                estimated_cost=cost,
                session_id=self.session_id,
                project_id=self.project_id,
            )
        )

    # -- reporting -----------------------------------------------------
    def session_totals(self) -> dict[str, Any]:
        return self._storage.usage_totals(session_id=self.session_id)

    def budget_state(self) -> dict[str, Any]:
        totals = self.session_totals()
        spent = totals.get("cost")
        if self.budget_usd is None or spent is None:
            return {"budget": self.budget_usd, "spent": spent, "over": False, "ratio": None}
        ratio = spent / self.budget_usd if self.budget_usd > 0 else 0.0
        return {
            "budget": self.budget_usd,
            "spent": spent,
            "over": spent >= self.budget_usd,
            "ratio": round(ratio, 4),
        }
