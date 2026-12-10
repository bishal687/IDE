from __future__ import annotations

from pathlib import Path

from aura.ai.model_capabilities import ModelCapabilityStore


def test_model_capability_store_roundtrip(tmp_path: Path) -> None:
    store = ModelCapabilityStore(tmp_path / "caps.json")
    store.update("qwen2.5-coder:3b", "ollama", smoke_ok=True, smoke_detail="OK")
    store.update("qwen2.5-coder:3b", "ollama", tool_call_ok=False, tool_call_detail="no tool call")

    rec = store.get("qwen2.5-coder:3b", "ollama")
    assert rec.smoke_ok is True
    assert rec.smoke_detail == "OK"
    assert rec.tool_call_ok is False
    assert "no tool call" in rec.tool_call_detail
