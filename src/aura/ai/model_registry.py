"""Model presets and registry for multi-provider support."""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class ModelPreset:
    id: str
    provider: str
    label: str
    base_url: str = ""
    context_length: int = 4096


# Curated defaults so users do not need to know exact IDs.
PRESETS: list[ModelPreset] = [
    # Ollama — local native API (/api/chat)
    ModelPreset("qwen2.5-coder:3b", "ollama", "Qwen 2.5 Coder 3B (local)", context_length=32768),
    ModelPreset("qwen2.5-coder:7b", "ollama", "Qwen 2.5 Coder 7B (local)", context_length=32768),
    ModelPreset("qwen3-coder:30b", "ollama", "Qwen3 Coder 30B (Kilo recommended, large)", context_length=32768),
    ModelPreset("devstral:24b", "ollama", "Devstral 24B (alternative, large)", context_length=32768),
    ModelPreset("llama3.2:3b", "ollama", "Llama 3.2 3B (local)", context_length=128000),
    ModelPreset("mistral:7b", "ollama", "Mistral 7B (local)", context_length=32768),

    # Ollama OpenAI-compatible (/v1) — useful for Kilo-compatible tool calling tests
    ModelPreset("qwen3-coder:30b", "ollama_v1", "Qwen3 Coder 30B via /v1 (large)", base_url="http://127.0.0.1:11434/v1", context_length=32768),
    ModelPreset("devstral:24b", "ollama_v1", "Devstral 24B via /v1 (large)", base_url="http://127.0.0.1:11434/v1", context_length=32768),
    ModelPreset("qwen2.5-coder:7b", "ollama_v1", "Qwen2.5 Coder 7B via /v1", base_url="http://127.0.0.1:11434/v1", context_length=32768),
    ModelPreset("qwen2.5-coder:3b", "ollama_v1", "Qwen2.5 Coder 3B via /v1", base_url="http://127.0.0.1:11434/v1", context_length=32768),

    # Ollama Cloud — OpenAI-compatible API
    ModelPreset("ollama-cloud/qwen2.5-coder:3b", "ollama_cloud", "Ollama Cloud Qwen 2.5 Coder 3B", base_url="https://ollama.com/v1", context_length=32768),
    ModelPreset("ollama-cloud/llama3.2:3b", "ollama_cloud", "Ollama Cloud Llama 3.2 3B", base_url="https://ollama.com/v1", context_length=128000),

    # llama.cpp server — OpenAI-compatible local server
    ModelPreset("local-model", "llamacpp", "llama.cpp server", base_url="http://127.0.0.1:8080/v1", context_length=4096),

    # OpenAI / OpenAI-compatible
    ModelPreset("gpt-4o-mini", "openai", "OpenAI GPT-4o mini", base_url="https://api.openai.com/v1", context_length=128000),
    ModelPreset("gpt-4o", "openai", "OpenAI GPT-4o", base_url="https://api.openai.com/v1", context_length=128000),
    ModelPreset("o3-mini", "openai", "OpenAI o3-mini", base_url="https://api.openai.com/v1", context_length=200000),

    # Anthropic
    ModelPreset("claude-3-5-sonnet-20241022", "anthropic", "Claude 3.5 Sonnet", base_url="https://api.anthropic.com", context_length=200000),
    ModelPreset("claude-3-opus-20240229", "anthropic", "Claude 3 Opus", base_url="https://api.anthropic.com", context_length=200000),

    # Google Gemini (OpenAI-compatible endpoint)
    ModelPreset("gemini-2.0-flash-exp", "gemini", "Gemini 2.0 Flash Experimental", base_url="https://generativelanguage.googleapis.com/v1beta/openai/", context_length=1000000),
    ModelPreset("gemini-1.5-pro", "gemini", "Gemini 1.5 Pro", base_url="https://generativelanguage.googleapis.com/v1beta/openai/", context_length=2000000),
    ModelPreset("gemini-1.5-flash", "gemini", "Gemini 1.5 Flash", base_url="https://generativelanguage.googleapis.com/v1beta/openai/", context_length=1000000),

    # Groq (OpenAI-compatible endpoint)
    ModelPreset("llama-3.3-70b-versatile", "groq", "Llama 3.3 70B Versatile (Groq)", base_url="https://api.groq.com/openai/v1", context_length=128000),
    ModelPreset("llama-3.1-70b-versatile", "groq", "Llama 3.1 70B Versatile (Groq)", base_url="https://api.groq.com/openai/v1", context_length=128000),
    ModelPreset("mixtral-8x7b-32768", "groq", "Mixtral 8x7B (Groq)", base_url="https://api.groq.com/openai/v1", context_length=32768),
    ModelPreset("gemma2-9b-it", "groq", "Gemma 2 9B (Groq)", base_url="https://api.groq.com/openai/v1", context_length=8192),

    # OpenRouter
    ModelPreset("anthropic/claude-3.5-sonnet", "openrouter", "Claude 3.5 Sonnet (OpenRouter)", base_url="https://openrouter.ai/api/v1", context_length=200000),
    ModelPreset("openai/gpt-4o", "openrouter", "GPT-4o (OpenRouter)", base_url="https://openrouter.ai/api/v1", context_length=128000),
    ModelPreset("google/gemini-pro-1.5", "openrouter", "Gemini Pro 1.5 (OpenRouter)", base_url="https://openrouter.ai/api/v1", context_length=2000000),
    ModelPreset("meta-llama/llama-3.1-70b-instruct", "openrouter", "Llama 3.1 70B (OpenRouter)", base_url="https://openrouter.ai/api/v1", context_length=128000),
]

_PROVIDER_LABELS: dict[str, str] = {
    "ollama": "Ollama (local)",
    "ollama_v1": "Ollama /v1 (local OpenAI-compatible)",
    "ollama_cloud": "Ollama Cloud",
    "llamacpp": "llama.cpp server (local)",
    "openai": "OpenAI",
    "anthropic": "Anthropic",
    "gemini": "Google Gemini",
    "groq": "Groq",
    "openrouter": "OpenRouter",
    "openai_compatible": "OpenAI-compatible",
}


def presets_for_provider(provider: str) -> list[ModelPreset]:
    return [p for p in PRESETS if p.provider == provider]


def provider_label(provider: str) -> str:
    return _PROVIDER_LABELS.get(provider, provider)


def all_providers() -> list[str]:
    return ["ollama", "ollama_v1", "ollama_cloud", "llamacpp", "openai", "anthropic", "gemini", "groq", "openrouter", "openai_compatible"]
