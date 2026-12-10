from __future__ import annotations

import json
from pathlib import Path

from aura.integrations.kilo_config import KiloConfigManager, default_global_config_path


def test_default_global_config_prefers_existing_jsonc(tmp_path: Path, monkeypatch) -> None:
    home = tmp_path / "home"
    cfg_dir = home / ".config" / "kilo"
    cfg_dir.mkdir(parents=True)
    (cfg_dir / "kilo.jsonc").write_text("{/* comment */}\n", encoding="utf-8")
    monkeypatch.setattr(Path, "home", lambda: home)
    p = default_global_config_path()
    assert p.name == "kilo.jsonc"


def test_jsonc_sidecar_write_preserves_original(tmp_path: Path) -> None:
    jsonc = tmp_path / "kilo.jsonc"
    jsonc.write_text('{"theme":"dark","provider":{"openai":{"apiKey":"x"}}}\n', encoding="utf-8")
    mgr = KiloConfigManager(jsonc)
    change = mgr.ensure_local_ollama(
        model="qwen2.5-coder:7b",
        allow_sidecar_for_jsonc=True,
    )
    assert change.changed is True
    assert change.path.name == "kilo.json"
    assert change.path.exists()
    # original JSONC untouched
    assert jsonc.read_text(encoding="utf-8").startswith('{"theme"')
    data = json.loads(change.path.read_text(encoding="utf-8"))
    assert data["provider"]["openai"]["apiKey"] == "x"
    assert data["provider"]["ollama"]["baseURL"].endswith("/v1")
    assert data["model"] == "ollama/qwen2.5-coder:7b"
