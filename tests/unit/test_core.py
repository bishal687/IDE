from pathlib import Path

import pytest

from aura.core.config import AppConfig, ConfigService
from aura.core.workspace import WorkspaceManager


def test_config_round_trip(tmp_path: Path) -> None:
    cfg_path = tmp_path / "config.json"
    svc = ConfigService(cfg_path)
    svc.config.editor.font_size = 14
    svc.config.ai.provider = "ollama"
    svc.add_recent_workspace(str(tmp_path / "ws"))

    svc2 = ConfigService(cfg_path)
    loaded = svc2.load()
    assert loaded.editor.font_size == 14
    assert loaded.ai.provider == "ollama"
    assert loaded.recent_workspaces[0] == str(tmp_path / "ws")


def test_workspace_sandbox(tmp_path: Path) -> None:
    ws = tmp_path / "ws"
    ws.mkdir()
    inside = ws / "file.txt"
    inside.write_text("ok", encoding="utf-8")
    mgr = WorkspaceManager()
    mgr.open(ws)
    assert mgr.resolve("file.txt") == inside.resolve()
    assert mgr.is_within_workspace(inside)
    outside = tmp_path / "outside.txt"
    outside.write_text("no", encoding="utf-8")
    assert not mgr.is_within_workspace(outside)
    with pytest.raises(PermissionError):
        mgr.resolve(outside)


def test_app_config_defaults() -> None:
    cfg = AppConfig()
    assert cfg.theme == "dark"
    assert cfg.editor.tab_width == 4
    assert cfg.ai.temperature == 0.2


def test_legacy_unused_settings_are_ignored() -> None:
    cfg = AppConfig.model_validate(
        {
            "editor": {"show_minimap": True},
            "ai": {"context_length": 8192, "stream": False},
        }
    )
    assert not hasattr(cfg.editor, "show_minimap")
    assert not hasattr(cfg.ai, "context_length")
    assert not hasattr(cfg.ai, "stream")
