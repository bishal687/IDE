from __future__ import annotations

import json
import os
from pathlib import Path

from aura.ai.model_catalog import recommend_profiles
from aura.core.hardware import HardwareSnapshot
from aura.integrations.kilo_config import KiloConfigManager
from aura.integrations.ollama_runtime import OllamaRuntimeManager


class FakeResp:
    def __init__(self, payload):
        self._payload = json.dumps(payload).encode("utf-8")

    def read(self):
        return self._payload

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        return False

    def __iter__(self):
        return iter([])


def test_ollama_status_detects_api_and_models(monkeypatch, tmp_path: Path) -> None:
    mgr = OllamaRuntimeManager(base_url="http://127.0.0.1:11434", state_path=tmp_path / "ollama.json")
    monkeypatch.setattr(mgr, "detect_executable", lambda: "C:/ollama.exe")
    monkeypatch.setattr(mgr, "detect_version", lambda exe="": "ollama version is 0.40.21")

    def fake_get(path: str):
        if path == "/api/version":
            return {"version": "0.40.21"}
        if path == "/api/tags":
            return {"models": [{"name": "qwen2.5-coder:7b", "size": 123}]}
        if path == "/api/ps":
            return {"models": []}
        return None

    monkeypatch.setattr(mgr, "_get_json", fake_get)
    st = mgr.status()
    assert st.installed is True
    assert st.api_reachable is True
    assert st.version.startswith("ollama version")
    assert st.models[0]["name"] == "qwen2.5-coder:7b"


def test_kilo_config_writes_local_ollama_provider(tmp_path: Path) -> None:
    cfg = tmp_path / "kilo.json"
    mgr = KiloConfigManager(cfg)
    change = mgr.ensure_local_ollama(
        model="qwen3-coder:30b",
        base_url="http://localhost:11434/v1",
        context=32768,
        output=8192,
        tool_call=True,
    )
    assert change.changed is True
    data = json.loads(cfg.read_text(encoding="utf-8"))
    assert data["provider"]["ollama"]["baseURL"] == "http://localhost:11434/v1"
    assert data["model"] == "ollama/qwen3-coder:30b"
    assert data["provider"]["ollama"]["models"]["qwen3-coder:30b"]["limit"]["context"] == 32768
    assert data["provider"]["ollama"]["models"]["qwen3-coder:30b"]["tool_call"] is True

    # Second write is idempotent
    change2 = mgr.ensure_local_ollama(
        model="qwen3-coder:30b",
        base_url="http://localhost:11434/v1",
        context=32768,
        output=8192,
        tool_call=True,
    )
    assert change2.changed is False


def test_kilo_config_preserves_other_settings(tmp_path: Path) -> None:
    cfg = tmp_path / "kilo.json"
    cfg.write_text(json.dumps({"theme": "dark", "provider": {"openai": {"apiKey": "x"}}}), encoding="utf-8")
    mgr = KiloConfigManager(cfg)
    mgr.ensure_local_ollama(model="qwen2.5-coder:7b")
    data = json.loads(cfg.read_text(encoding="utf-8"))
    assert data["theme"] == "dark"
    assert data["provider"]["openai"]["apiKey"] == "x"
    assert data["provider"]["ollama"]["baseURL"].endswith("/v1")


def test_model_fit_marks_large_models_too_heavy_for_16gb() -> None:
    hw = HardwareSnapshot(
        os="Windows",
        cpu="Snapdragon X",
        cpu_cores=8,
        ram_total_bytes=16 * 1024**3,
        ram_available_bytes=8 * 1024**3,
        disk_free_bytes=200 * 1024**3,
        gpus=[{"name": "Adreno", "vram_bytes": None, "vendor": "Qualcomm"}],
        gpu_name="Adreno",
        gpu_vram_bytes=None,
        gpu_vendor="Qualcomm",
        acceleration="cpu-or-unknown",
    )
    recs = recommend_profiles(hw)
    by_id = {r["id"]: r for r in recs}
    assert by_id["qwen3-coder:30b"]["fit_status"] == "too_heavy"
    assert by_id["devstral:24b"]["fit_status"] == "too_heavy"
    assert by_id["qwen2.5-coder:7b"]["fit_status"] in {"compatible", "unknown"}

def test_local_only_blocks_remote_provider() -> None:
    import pytest

    from aura.ai.model_manager import ModelConnectionError, ModelManager
    from aura.core.config import AppConfig

    cfg = AppConfig()
    cfg.ai.provider = "openai"
    cfg.ai.base_url = "https://api.openai.com/v1"
    cfg.ai.local_only = True
    mm = ModelManager(cfg)
    with pytest.raises(ModelConnectionError):
        mm._provider_config()


def test_local_only_allows_local_ollama() -> None:
    from aura.ai.model_manager import ModelManager
    from aura.core.config import AppConfig

    cfg = AppConfig()
    cfg.ai.provider = "ollama"
    cfg.ai.base_url = "http://127.0.0.1:11434"
    cfg.ai.local_only = True
    mm = ModelManager(cfg)
    pc = mm._provider_config()
    assert pc.provider == "ollama"

def test_recover_managed_state_clears_stale_pid(tmp_path: Path) -> None:
    mgr = OllamaRuntimeManager(state_path=tmp_path / "ollama.json")
    mgr._save_state({"pid": 999999, "owned_by_kali": True, "base_url": "http://127.0.0.1:11434"})
    res = mgr.recover_managed_state()
    assert res["cleared"] is True
    assert mgr._load_state() == {}


def test_adopt_running_service_records_observed_not_owned(tmp_path: Path, monkeypatch) -> None:
    mgr = OllamaRuntimeManager(state_path=tmp_path / "ollama.json")
    monkeypatch.setattr(mgr, "status", lambda: type("S", (), {"api_reachable": True})())
    rec = mgr.adopt_running_service()
    assert rec["owned_by_kali"] is False
    assert rec["external"] is True
    assert rec["api_reachable"] is True

def test_smoke_test_uses_generate_endpoint(tmp_path: Path, monkeypatch) -> None:
    mgr = OllamaRuntimeManager(state_path=tmp_path / "ollama.json")
    seen = {}

    def fake_post(path, payload):
        seen["path"] = path
        seen["payload"] = payload
        return {"response": "OK", "done": True}

    monkeypatch.setattr(mgr, "_post_json", fake_post)
    res = mgr.smoke_test("qwen2.5-coder:7b")
    assert seen["path"] == "/api/generate"
    assert seen["payload"]["model"] == "qwen2.5-coder:7b"
    assert seen["payload"]["stream"] is False
    assert res["response"] == "OK"


def test_stop_without_confirmation_is_refused(tmp_path: Path, monkeypatch) -> None:
    mgr = OllamaRuntimeManager(state_path=tmp_path / "ollama.json")
    mgr._save_state({"pid": os.getpid(), "owned_by_kali": True, "base_url": "http://127.0.0.1:11434"})

    killed: list[int] = []
    monkeypatch.setattr("aura.integrations.ollama_runtime._pid_alive", lambda pid: True)
    monkeypatch.setattr(
        "aura.integrations.ollama_runtime._terminate_pid",
        lambda pid, force=False: killed.append(pid),
    )
    monkeypatch.setattr(mgr, "status", lambda: type("S", (), {"error": ""})())

    st = mgr.stop()
    assert killed == []
    assert "confirmation" in st.error.lower()
    assert mgr._load_state().get("pid") == os.getpid()


def test_stop_with_confirmation_terminates_process(tmp_path: Path, monkeypatch) -> None:
    mgr = OllamaRuntimeManager(state_path=tmp_path / "ollama.json")
    mgr._save_state({"pid": 4242, "owned_by_kali": True, "base_url": "http://127.0.0.1:11434"})

    killed: list[tuple[int, bool]] = []
    monkeypatch.setattr("aura.integrations.ollama_runtime._pid_alive", lambda pid: True)
    monkeypatch.setattr(
        "aura.integrations.ollama_runtime._terminate_pid",
        lambda pid, force=False: killed.append((pid, force)),
    )
    monkeypatch.setattr(mgr, "status", lambda: type("S", (), {"error": ""})())

    mgr.stop(confirmed=True)
    assert killed == [(4242, False)]
    assert mgr._load_state() == {}


def test_stop_with_force_escalates_signal(tmp_path: Path, monkeypatch) -> None:
    mgr = OllamaRuntimeManager(state_path=tmp_path / "ollama.json")
    mgr._save_state({"pid": 4242, "owned_by_kali": True, "base_url": "http://127.0.0.1:11434"})

    killed: list[tuple[int, bool]] = []
    monkeypatch.setattr("aura.integrations.ollama_runtime._pid_alive", lambda pid: True)
    monkeypatch.setattr(
        "aura.integrations.ollama_runtime._terminate_pid",
        lambda pid, force=False: killed.append((pid, force)),
    )
    monkeypatch.setattr(mgr, "status", lambda: type("S", (), {"error": ""})())

    mgr.stop(force=True)
    assert killed == [(4242, True)]


def test_state_is_written_atomically(tmp_path: Path) -> None:
    state_path = tmp_path / "ollama.json"
    mgr = OllamaRuntimeManager(state_path=state_path)
    mgr._save_state({"pid": 1, "owned_by_kali": True})

    assert json.loads(state_path.read_text(encoding="utf-8"))["pid"] == 1
    assert [p.name for p in tmp_path.iterdir()] == ["ollama.json"]
