"""Model pricing table and cost estimation.

Prices are USD per 1,000,000 tokens. Only models we can source a public price for are
listed; anything else returns ``None`` so callers can render "unavailable" instead of
inventing a number.

Keep this table small and honest. A wrong price is worse than no price.
"""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class ModelPrice:
    """USD per million tokens."""

    input: float
    output: float
    cached_input: float | None = None


# Keys are matched case-insensitively against the model id returned by the provider.
# Longest-prefix match wins, so "gpt-4o-mini" resolves before "gpt-4o".
PRICES: dict[str, ModelPrice] = {
    # -- OpenAI -------------------------------------------------------------
    "gpt-4o": ModelPrice(input=2.50, output=10.00, cached_input=1.25),
    "gpt-4o-mini": ModelPrice(input=0.15, output=0.60, cached_input=0.075),
    "gpt-4.1": ModelPrice(input=2.00, output=8.00, cached_input=0.50),
    "gpt-4.1-mini": ModelPrice(input=0.40, output=1.60, cached_input=0.10),
    "o3-mini": ModelPrice(input=1.10, output=4.40, cached_input=0.55),
    "o4-mini": ModelPrice(input=1.10, output=4.40, cached_input=0.275),
    # -- Anthropic ----------------------------------------------------------
    "claude-3-5-sonnet": ModelPrice(input=3.00, output=15.00, cached_input=0.30),
    "claude-3-5-haiku": ModelPrice(input=0.80, output=4.00, cached_input=0.08),
    "claude-3-opus": ModelPrice(input=15.00, output=75.00, cached_input=1.50),
    "claude-sonnet-4": ModelPrice(input=3.00, output=15.00, cached_input=0.30),
    # -- Google -------------------------------------------------------------
    "gemini-2.0-flash": ModelPrice(input=0.10, output=0.40, cached_input=0.025),
    "gemini-1.5-flash": ModelPrice(input=0.075, output=0.30, cached_input=0.01875),
    "gemini-1.5-pro": ModelPrice(input=1.25, output=5.00, cached_input=0.3125),
    # -- Groq ---------------------------------------------------------------
    "llama-3.3-70b": ModelPrice(input=0.59, output=0.79),
    "llama-3.1-8b": ModelPrice(input=0.05, output=0.08),
    # -- Ollama Cloud (selected) -------------------------------------------
    "gpt-oss:120b": ModelPrice(input=0.15, output=0.60, cached_input=0.014),
    "gpt-oss:20b": ModelPrice(input=0.07, output=0.30, cached_input=0.035),
    "deepseek-v4.1-flash": ModelPrice(input=0.30, output=1.20, cached_input=0.006),
}

# Local inference has no per-token price. Explicit zero is correct here (unlike unknown
# models) because the user genuinely pays nothing per token.
LOCAL_PROVIDERS = {"ollama", "llamacpp", "lmstudio", "vllm", "local"}


def _lookup(model: str) -> ModelPrice | None:
    key = model.strip().lower()
    if not key:
        return None
    if key in PRICES:
        return PRICES[key]
    # Longest-prefix match so "gpt-4o-mini-2024-07-18" resolves to gpt-4o-mini, not gpt-4o.
    candidates = [k for k in PRICES if key.startswith(k)]
    if candidates:
        return PRICES[max(candidates, key=len)]
    # Also try tag-stripped form: "llama3.2:3b" -> "llama3.2"
    base = key.split(":", 1)[0]
    if base != key:
        return _lookup(base)
    return None


def estimate_cost(
    model: str,
    input_tokens: int,
    output_tokens: int,
    cached_tokens: int = 0,
    provider: str = "",
) -> float | None:
    """Return estimated USD cost, or ``None`` when the price is unknown.

    ``None`` is a first-class answer: the UI must show "unavailable" rather than $0.00.
    """
    if provider.lower() in LOCAL_PROVIDERS:
        # Local inference: no metered cost. Only report 0.0 if we know it's local.
        return 0.0
    price = _lookup(model)
    if price is None:
        return None
    cached = min(max(cached_tokens, 0), max(input_tokens, 0))
    uncached = max(input_tokens - cached, 0)
    cached_rate = price.cached_input if price.cached_input is not None else price.input
    cost = (
        uncached * price.input
        + cached * cached_rate
        + max(output_tokens, 0) * price.output
    ) / 1_000_000
    return round(cost, 6)
