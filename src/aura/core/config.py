"""Application configuration models and persistence."""
from __future__ import annotations

import json
import os
import uuid
from pathlib import Path
from typing import Any

from platformdirs import user_config_dir, user_data_dir
from pydantic import BaseModel, Field

APP_NAME = "AURA_IDE"
APP_AUTHOR = "AURA"


def config_dir() -> Path:
    """Config folder. ``AURA_CONFIG_DIR`` keeps it inside the repo if you want."""
    override = os.environ.get("AURA_CONFIG_DIR")
    path = Path(override) if override else Path(user_config_dir(APP_NAME, APP_AUTHOR))
    path.mkdir(parents=True, exist_ok=True)
    return path


def data_dir() -> Path:
    """Data folder (SQLite, logs). ``AURA_DATA_DIR`` overrides the default."""
    override = os.environ.get("AURA_DATA_DIR")
    path = Path(override) if override else Path(user_data_dir(APP_NAME, APP_AUTHOR))
    path.mkdir(parents=True, exist_ok=True)
    return path


class WindowState(BaseModel):
    width: int = 1400
    height: int = 900
    maximized: bool = False


class EditorSettings(BaseModel):
    font_family: str = "Consolas"
    font_size: int = 11
    tab_width: int = 4
    word_wrap: bool = False


class TerminalSettings(BaseModel):
    shell: str = ""
    font_family: str = "Consolas"
    font_size: int = 10


class AISettings(BaseModel):
    # Local providers by default: Ollama on loopback. No cloud account or key needed.
    provider: str = "ollama"
    base_url: str = ""
    api_key: str = Field(default="", exclude=True)  # Stored in keyring, not config
    model_path: str = ""
    model_name: str = ""
    temperature: float = 0.2
    # Soft ceiling for a single agent session, in USD. None disables the warning.
    session_budget_usd: float | None = 2.0
    # When true, block non-local model endpoints (best-effort).
    local_only: bool = False
    # Local Ollama/Kilo model limits (used when writing Kilo config).
    ollama_context_tokens: int = 32768
    ollama_output_tokens: int = 8192
    # Optional role assignments (model IDs/names). Empty means use active model.
    role_coding_agent: str = ""
    role_fast_assistant: str = ""
    role_code_review: str = ""
    role_prompt_enhancement: str = ""
    role_documentation: str = ""


class ApprovalSettings(BaseModel):
    """Controls how the agent's destructive tools are gated.

    ``policy`` values:
      * ``"ask"``   - always prompt (safest; current behaviour)
      * ``"auto"``  - approve automatically unless the rule is ``deny``
      * ``"deny"``  - refuse destructive tools entirely
    ``auto_approve_tools`` overrides individual tools to auto under the ``ask`` policy.
    ``deny_patterns`` are regexes matched against shell commands; a match forces a prompt
    even under ``auto``.
    """

    policy: str = "ask"
    # Local execution mode: supervised, trusted (recommended), advanced.
    mode: str = "trusted"
    auto_approve_tools: list[str] = Field(default_factory=list)
    deny_patterns: list[str] = Field(
        default_factory=lambda: [
            r"\brm\s+-rf\s+[/~]",
            r"\bformat\b",
            r"\bmkfs\b",
            r"\bdd\s+if=",
            r":\(\)\s*\{.*\};\s*:",
            r"\bshutdown\b",
            r"\bgit\s+push\s+--force",
        ]
    )


class KiloSettings(BaseModel):
    """Settings for the separately installed Kilo CLI / ACP integration."""

    binary: str = "kilo"
    default_mode: str = ""
    default_model: str = ""
    prefer_project_config: bool = True


class AppConfig(BaseModel):
    recent_workspaces: list[str] = Field(default_factory=list)
    last_workspace: str = ""
    window: WindowState = Field(default_factory=WindowState)
    editor: EditorSettings = Field(default_factory=EditorSettings)
    terminal: TerminalSettings = Field(default_factory=TerminalSettings)
    ai: AISettings = Field(default_factory=AISettings)
    kilo: KiloSettings = Field(default_factory=KiloSettings)
    approval: ApprovalSettings = Field(default_factory=ApprovalSettings)
    theme: str = "dark"


def apply_env_overrides(config: AppConfig) -> AppConfig:
    """Let ``.env`` / real environment set local model settings.

    Only keys that exist in the environment are applied, so config.json stays
    the source of truth for everything else.
    """
    mapping = {
        "AURA_PROVIDER": "provider",
        "AURA_BASE_URL": "base_url",
        "AURA_MODEL_NAME": "model_name",
        "AURA_API_KEY": "api_key",
    }
    for env_key, attr in mapping.items():
        value = os.environ.get(env_key)
        if value:
            setattr(config.ai, attr, value)
    return config


class ConfigService:
    def __init__(self, path: Path | None = None) -> None:
        self.path = path or (config_dir() / "config.json")
        self.config = AppConfig()
        self._migrated = False

    def load(self) -> AppConfig:
        if self.path.exists():
            try:
                data = json.loads(self.path.read_text(encoding="utf-8"))
                # Migrate API keys to keyring if they exist in config
                from aura.core.secrets import SecretStore, migrate_config_to_keyring

                store = SecretStore()
                if store.is_secure:
                    before = json.dumps(data, sort_keys=True, default=str)
                    data = migrate_config_to_keyring(data, store)
                    if json.dumps(data, sort_keys=True, default=str) != before:
                        self._migrated = True
                        try:
                            self._write_text(json.dumps(data, indent=2))
                        except OSError:
                            pass
                self.config = AppConfig.model_validate(data)
            except Exception:
                # A broken or old config file must never block startup.
                self.config = AppConfig()
        return apply_env_overrides(self.config)

    def save(self) -> None:
        payload: dict[str, Any] = self.config.model_dump()
        self._write_text(json.dumps(payload, indent=2))

    def _write_text(self, text: str) -> None:
        """Write the config file atomically (temp file plus os.replace)."""
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp_path = self.path.with_name(f"{self.path.name}.{uuid.uuid4().hex}.tmp")
        try:
            with open(tmp_path, "w", encoding="utf-8") as handle:
                handle.write(text)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(tmp_path, self.path)
        except OSError:
            try:
                tmp_path.unlink()
            except OSError:
                pass
            raise

    def add_recent_workspace(self, workspace: str) -> None:
        ws = str(Path(workspace))
        recents = [p for p in self.config.recent_workspaces if p != ws]
        recents.insert(0, ws)
        self.config.recent_workspaces = recents[:10]
        self.config.last_workspace = ws
        self.save()
