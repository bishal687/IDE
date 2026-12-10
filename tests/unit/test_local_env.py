from pathlib import Path

from aura.core.config import AppConfig, ConfigService, apply_env_overrides
from aura.core.env import load_dotenv


def test_load_dotenv_missing_file_is_noop(tmp_path: Path) -> None:
    assert load_dotenv(tmp_path / "nope.env") == {}


def test_load_dotenv_parses_and_respects_existing(monkeypatch, tmp_path: Path) -> None:
    env_file = tmp_path / ".env"
    env_file.write_text(
        "# comment\nAURA_PROVIDER=ollama\nexport AURA_MODEL_NAME='qwen2.5-coder:3b'\n",
        encoding="utf-8",
    )
    monkeypatch.delenv("AURA_PROVIDER", raising=False)
    monkeypatch.delenv("AURA_MODEL_NAME", raising=False)
    applied = load_dotenv(env_file)
    assert applied["AURA_PROVIDER"] == "ollama"
    assert applied["AURA_MODEL_NAME"] == "qwen2.5-coder:3b"


def test_env_overrides_apply_to_ai_settings(monkeypatch) -> None:
    monkeypatch.setenv("AURA_PROVIDER", "llamacpp")
    monkeypatch.setenv("AURA_MODEL_NAME", "local-model")
    cfg = apply_env_overrides(AppConfig())
    assert cfg.ai.provider == "llamacpp"
    assert cfg.ai.model_name == "local-model"


def test_broken_config_file_falls_back_to_defaults(tmp_path: Path) -> None:
    cfg_file = tmp_path / "config.json"
    cfg_file.write_text("{ not json", encoding="utf-8")
    svc = ConfigService(cfg_file)
    assert svc.load().ai.provider == "ollama"
