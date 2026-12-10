"""Persisted local-model capability/validation results.

This stores only local test outcomes (smoke/tool-call). It never infers
capability from model names.
"""
from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from aura.core.config import data_dir


@dataclass
class ModelCapabilityRecord:
    model: str
    provider: str = ""
    smoke_ok: bool | None = None
    smoke_detail: str = ""
    tool_call_ok: bool | None = None
    tool_call_detail: str = ""
    last_tested_at: str = ""
    notes: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


class ModelCapabilityStore:
    def __init__(self, path: Path | None = None) -> None:
        self.path = path or (data_dir() / "model_capabilities.json")

    def _load(self) -> dict[str, Any]:
        if not self.path.exists():
            return {"models": {}}
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
        except Exception:
            return {"models": {}}
        if not isinstance(data, dict):
            return {"models": {}}
        models = data.get("models")
        if not isinstance(models, dict):
            data["models"] = {}
        return data

    def _save(self, data: dict[str, Any]) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        tmp.replace(self.path)

    def get(self, model: str, provider: str = "") -> ModelCapabilityRecord:
        data = self._load()
        key = self._key(model, provider)
        raw = data["models"].get(key)
        if not isinstance(raw, dict):
            # fallback: any provider entry for same model
            for k, v in data["models"].items():
                if isinstance(v, dict) and v.get("model") == model:
                    raw = v
                    break
        if not isinstance(raw, dict):
            return ModelCapabilityRecord(model=model, provider=provider)
        return ModelCapabilityRecord(
            model=str(raw.get("model") or model),
            provider=str(raw.get("provider") or provider),
            smoke_ok=raw.get("smoke_ok"),
            smoke_detail=str(raw.get("smoke_detail") or ""),
            tool_call_ok=raw.get("tool_call_ok"),
            tool_call_detail=str(raw.get("tool_call_detail") or ""),
            last_tested_at=str(raw.get("last_tested_at") or ""),
            notes=str(raw.get("notes") or ""),
        )

    def update(self, model: str, provider: str = "", **fields: Any) -> ModelCapabilityRecord:
        data = self._load()
        key = self._key(model, provider)
        current = data["models"].get(key)
        if not isinstance(current, dict):
            current = {"model": model, "provider": provider}
        current.update(fields)
        current["model"] = model
        current["provider"] = provider
        data["models"][key] = current
        self._save(data)
        return self.get(model, provider)

    @staticmethod
    def _key(model: str, provider: str = "") -> str:
        p = (provider or "any").strip().lower()
        m = (model or "").strip()
        return f"{p}::{m}"
