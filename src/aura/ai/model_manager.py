"""Provider factory and model manager."""
from __future__ import annotations

from collections.abc import AsyncIterator
from dataclasses import dataclass
from typing import Any

import httpx

from aura.ai.base import ChatMessage, ModelInfo, StreamChunk
from aura.ai.providers.anthropic import AnthropicProvider
from aura.ai.providers.ollama import OllamaProvider
from aura.ai.providers.ollama_openai import OllamaOpenAICompatProvider
from aura.ai.providers.openai_compat import OpenAICompatibleProvider
from aura.core.config import AppConfig


@dataclass
class ProviderConfig:
    provider: str
    base_url: str
    api_key: str
    model: str


class ModelConnectionError(RuntimeError):
    """A provider endpoint could not be reached."""


class ModelManager:
    def __init__(self, config: AppConfig) -> None:
        self.config = config
        self._secret_store: Any = None

    def _get_secret_store(self):
        """Lazy load the secret store."""
        if self._secret_store is None:
            from aura.core.secrets import SecretStore
            self._secret_store = SecretStore()
        return self._secret_store

    def _provider_config(self) -> ProviderConfig:
        ai = self.config.ai
        provider = (ai.provider or "ollama").lower()
        base_url = ai.base_url or ""
        api_key = ai.api_key or ""

        # Local-only mode: block remote providers/endpoints.
        if getattr(ai, "local_only", False):
            local_providers = {"ollama", "ollama_v1", "llamacpp", "openai_compatible"}
            if provider not in local_providers:
                raise ModelConnectionError(
                    f"Local-only mode is enabled; provider '{provider}' is blocked. "
                    "Use Ollama or a local OpenAI-compatible server."
                )
            if base_url and not self._is_local_url(base_url):
                raise ModelConnectionError(
                    f"Local-only mode is enabled; remote base URL blocked: {base_url}"
                )

        # Try to get API key from keyring if not in config
        if not api_key and provider not in ("ollama", "ollama_v1", "llamacpp"):
            store = self._get_secret_store()
            keyring_key = store.get(provider)
            if keyring_key:
                api_key = keyring_key

        model = ai.model_name or ai.model_path or ""
        if provider == "ollama":
            base_url = base_url or "http://127.0.0.1:11434"
            model = model or "qwen2.5-coder:3b"
        elif provider == "ollama_v1":
            base_url = base_url or "http://127.0.0.1:11434/v1"
            model = model or "qwen3-coder:30b"
        elif provider == "ollama_cloud":
            base_url = base_url or "https://ollama.com/v1"
            model = model or "qwen2.5-coder:3b"
        elif provider == "llamacpp":
            base_url = base_url or "http://127.0.0.1:8080/v1"
            model = model or "local-model"
        elif provider == "anthropic":
            base_url = base_url or "https://api.anthropic.com"
        elif provider == "openai":
            base_url = base_url or "https://api.openai.com/v1"
        elif provider == "gemini":
            base_url = base_url or "https://generativelanguage.googleapis.com/v1beta/openai/"
            model = model or "gemini-2.0-flash-exp"
        elif provider == "groq":
            base_url = base_url or "https://api.groq.com/openai/v1"
            model = model or "llama-3.3-70b-versatile"
        elif provider == "openrouter":
            base_url = base_url or "https://openrouter.ai/api/v1"
            model = model or "anthropic/claude-3.5-sonnet"
        return ProviderConfig(provider=provider, base_url=base_url, api_key=api_key, model=model)

    def get_provider(self):
        pc = self._provider_config()
        if pc.provider == "ollama":
            # If user configured /v1 endpoint, use OpenAI-compatible transport.
            if pc.base_url.rstrip("/").endswith("/v1"):
                return OllamaOpenAICompatProvider(base_url=pc.base_url)
            return OllamaProvider(base_url=pc.base_url)
        if pc.provider == "ollama_v1":
            return OllamaOpenAICompatProvider(base_url=pc.base_url)
        if pc.provider == "ollama_cloud":
            return OpenAICompatibleProvider(base_url=pc.base_url, api_key=pc.api_key)
        if pc.provider == "anthropic":
            return AnthropicProvider(base_url=pc.base_url, api_key=pc.api_key)
        # llamacpp, openai, gemini, groq, openrouter, openai_compatible all use OpenAI-compatible API
        return OpenAICompatibleProvider(base_url=pc.base_url, api_key=pc.api_key)

    def get_model(self, role: str = "") -> str:
        """Return model for a role, falling back to active model."""
        role_map = {
            "coding_agent": "role_coding_agent",
            "fast_assistant": "role_fast_assistant",
            "code_review": "role_code_review",
            "prompt_enhancement": "role_prompt_enhancement",
            "documentation": "role_documentation",
        }
        ai = self.config.ai
        attr = role_map.get(role or "")
        if attr:
            value = str(getattr(ai, attr, "") or "").strip()
            if value:
                return value
        return self._provider_config().model

    def suggest_ollama_model(self, installed: list[str]) -> str:
        """Pick a conservative default from installed Ollama models."""
        if not installed:
            return ""
        preferred = [
            "qwen2.5-coder:7b",
            "qwen2.5-coder:3b",
            "qwen3-coder:30b",
            "devstral:24b",
            "llama3.2:3b",
        ]
        lower = {m.lower(): m for m in installed}
        for candidate in preferred:
            if candidate.lower() in lower:
                return lower[candidate.lower()]
        for name in installed:
            n = name.lower()
            if "coder" in n or "code" in n:
                return name
        return installed[0]

    def set_api_key(self, provider: str, api_key: str) -> bool:
        """Store an API key for a provider in the keyring.

        Args:
            provider: Provider name (e.g., "openai", "anthropic")
            api_key: The API key to store

        Returns:
            True if stored successfully, False otherwise
        """
        store = self._get_secret_store()
        return store.set(provider, api_key)

    def get_api_key(self, provider: str) -> str | None:
        """Get the API key for a provider from the keyring.

        Args:
            provider: Provider name (e.g., "openai", "anthropic")

        Returns:
            The API key if found, None otherwise
        """
        store = self._get_secret_store()
        return store.get(provider)

    async def list_models(self) -> list[ModelInfo]:
        return await self.get_provider().list_models()

    async def chat(
        self,
        messages: list[ChatMessage],
        *,
        model: str | None = None,
        role: str | None = None,
        temperature: float | None = None,
        tools: list[dict[str, Any]] | None = None,
        stream: bool = True,
        options: dict[str, Any] | None = None,
        keep_alive: str | int | None = None,
    ) -> AsyncIterator[StreamChunk]:
        pc = self._provider_config()
        provider = self.get_provider()
        use_model = model or (self.get_model(role) if role else pc.model)
        temp = self.config.ai.temperature if temperature is None else temperature
        kwargs: dict[str, Any] = {
            "model": use_model,
            "temperature": temp,
            "tools": tools,
            "stream": stream,
        }
        if isinstance(provider, (OllamaProvider, OllamaOpenAICompatProvider)):
            merged_opts: dict[str, Any] = {}
            num_ctx = getattr(self.config.ai, "ollama_context_tokens", None)
            num_predict = getattr(self.config.ai, "ollama_output_tokens", None)
            if isinstance(num_ctx, int) and num_ctx > 0:
                merged_opts["num_ctx"] = num_ctx
            if isinstance(num_predict, int) and num_predict > 0:
                merged_opts["num_predict"] = num_predict
            if options:
                merged_opts.update(options)
            if merged_opts:
                kwargs["options"] = merged_opts
            if keep_alive is not None:
                kwargs["keep_alive"] = keep_alive
        try:
            async for chunk in provider.chat(messages, **kwargs):
                yield chunk
        except (httpx.ConnectError, httpx.ConnectTimeout) as exc:
            if pc.provider in ("ollama", "ollama_v1"):
                hint = self._ollama_help(use_model)
            else:
                hint = (
                    "Check the provider service, base URL, network connection, and credentials "
                    "with Tools > AI Model > Test Connection."
                )
            raise ModelConnectionError(
                f"Cannot connect to {pc.provider} at {pc.base_url}. {hint}"
            ) from exc
        except httpx.HTTPStatusError as exc:
            detail = self._http_error_detail(exc)
            if pc.provider in ("ollama", "ollama_v1") and exc.response.status_code == 404:
                raise ModelConnectionError(
                    f"Ollama model '{use_model}' was not found at {pc.base_url}. "
                    f"Pull it with `ollama pull {use_model}` or pick an installed model in Tools > AI Model. "
                    f"{detail}"
                ) from exc
            if pc.provider in ("ollama", "ollama_v1"):
                raise ModelConnectionError(
                    f"Ollama request failed ({exc.response.status_code}) for '{use_model}'. {detail} "
                    f"{self._ollama_help(use_model)}"
                ) from exc
            raise ModelConnectionError(
                f"{pc.provider} request failed ({exc.response.status_code}) for '{use_model}'. {detail}"
            ) from exc

    @staticmethod
    @staticmethod
    def _is_local_url(url: str) -> bool:
        u = (url or "").lower()
        return (
            u.startswith("http://127.0.0.1")
            or u.startswith("http://localhost")
            or u.startswith("https://127.0.0.1")
            or u.startswith("https://localhost")
            or u.startswith("http://[::1]")
            or u.startswith("https://[::1]")
        )

    @staticmethod
    def _http_error_detail(exc: httpx.HTTPStatusError) -> str:
        try:
            data = exc.response.json()
            if isinstance(data, dict):
                for key in ("error", "message", "detail"):
                    value = data.get(key)
                    if isinstance(value, str) and value.strip():
                        return value.strip()[:300]
                    if isinstance(value, dict):
                        msg = value.get("message") or value.get("error")
                        if isinstance(msg, str) and msg.strip():
                            return msg.strip()[:300]
        except Exception:
            pass
        text = (exc.response.text or "").strip()
        return text[:300]

    def _ollama_help(self, model: str) -> str:
        return (
            f"Start Ollama (`ollama serve`) and ensure `{model}` is installed (`ollama pull {model}`). "
            "Use Tools > AI Model to test the connection or select an installed model. "
            "Kilo CLI is a separate agent and is not used as a fallback."
        )
