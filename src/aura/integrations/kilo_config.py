"""Read/write Kilo CLI configuration for local Ollama provider setup.

Kali only manages the local Ollama provider fields it owns and preserves other
config keys. Writes are atomic and create a timestamped backup when replacing
an existing file.
"""
from __future__ import annotations

import json
import os
import shutil
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

DEFAULT_OLLAMA_V1 = "http://127.0.0.1:11434/v1"


def default_global_config_path() -> Path:
    # Kilo docs use ~/.config/kilo/kilo.json; on Windows this resolves under the user profile.
    base = Path.home() / ".config" / "kilo"
    json_path = base / "kilo.json"
    jsonc_path = base / "kilo.jsonc"
    if json_path.exists():
        return json_path
    if jsonc_path.exists():
        # Keep existing JSONC as source; writes will target a .json sidecar only with explicit confirmation.
        return jsonc_path
    return json_path


def default_project_config_path(project_root: Path) -> Path:
    candidates = [
        project_root / ".kilocode" / "kilo.json",
        project_root / ".kilocode" / "kilo.jsonc",
        project_root / "kilo.json",
        project_root / "kilo.jsonc",
    ]
    for candidate in candidates:
        if candidate.exists():
            return candidate
    # Prefer .kilocode/ when present; otherwise default to root kilo.json.
    if (project_root / ".kilocode").is_dir():
        return project_root / ".kilocode" / "kilo.json"
    return project_root / "kilo.json"


def writable_config_target(path: Path) -> Path:
    """Return a JSON path safe to write. Never auto-overwrite JSONC."""
    if path.suffix.lower() == ".jsonc":
        return path.with_suffix(".json")
    return path


@dataclass
class KiloConfigChange:
    path: Path
    changed: bool
    backup_path: Path | None = None
    warnings: list[str] = None  # type: ignore[assignment]

    def __post_init__(self) -> None:
        if self.warnings is None:
            self.warnings = []


class KiloConfigManager:
    def __init__(self, path: Path | None = None) -> None:
        self.path = path or default_global_config_path()

    def load(self) -> dict[str, Any]:
        if not self.path.exists():
            return {}
        text = self.path.read_text(encoding="utf-8")
        # Minimal JSONC support: strip // and /* */ comments when loading .jsonc.
        if self.path.suffix.lower() == ".jsonc":
            text = _strip_json_comments(text)
        data = json.loads(text or "{}")
        if not isinstance(data, dict):
            raise ValueError(f"Kilo config root must be an object: {self.path}")
        return data

    def inspect_local_ollama(self) -> dict[str, Any]:
        """Return a safe summary of local Ollama-related Kilo config state."""
        result: dict[str, Any] = {
            "path": str(self.path),
            "exists": self.path.exists(),
            "writable_json_target": str(writable_config_target(self.path)),
            "has_ollama_provider": False,
            "base_url": "",
            "model": "",
            "error": "",
        }
        try:
            data = self.load()
        except Exception as exc:
            result["error"] = str(exc)
            return result
        provider = data.get("provider")
        ollama = provider.get("ollama") if isinstance(provider, dict) else None
        result["base_url"] = ""
        if isinstance(ollama, dict):
            result["has_ollama_provider"] = True
            options = ollama.get("options") if isinstance(ollama.get("options"), dict) else {}
            result["base_url"] = str(
                ollama.get("baseURL")
                or ollama.get("base_url")
                or options.get("baseURL")
                or options.get("base_url")
                or ""
            )
            models = ollama.get("models")
            if isinstance(models, dict):
                result["registered_models"] = sorted(str(k) for k in models)
        model = data.get("model")
        if isinstance(model, str):
            result["model"] = model
        return result


    def save(self, data: dict[str, Any], *, allow_sidecar_for_jsonc: bool = False) -> KiloConfigChange:
        target = self.path
        warnings: list[str] = []
        if self.path.suffix.lower() == ".jsonc":
            if not allow_sidecar_for_jsonc:
                raise ValueError("Refusing to overwrite JSONC config automatically; use a .json config path.")
            target = writable_config_target(self.path)
            warnings.append(
                f"Existing JSONC config left untouched: {self.path}. "
                f"Wrote JSON config to {target}. Verify Kilo config precedence."
            )
        backup = None
        target.parent.mkdir(parents=True, exist_ok=True)
        if target.exists():
            stamp = time.strftime("%Y%m%d-%H%M%S")
            backup = target.with_name(f"{target.name}.bak.{stamp}")
            shutil.copy2(target, backup)
        tmp = target.with_suffix(target.suffix + ".tmp")
        tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        os.replace(tmp, target)
        return KiloConfigChange(path=target, changed=True, backup_path=backup, warnings=warnings)

    def ensure_local_ollama(
        self,
        *,
        model: str,
        base_url: str = DEFAULT_OLLAMA_V1,
        context: int | None = None,
        output: int | None = None,
        tool_call: bool | None = None,
        allow_sidecar_for_jsonc: bool = False,
    ) -> KiloConfigChange:
        data = self.load()
        before = json.dumps(data, sort_keys=True)
        provider = data.setdefault("provider", {})
        if not isinstance(provider, dict):
            raise ValueError("Kilo config 'provider' must be an object")
        ollama = provider.setdefault("ollama", {})
        if not isinstance(ollama, dict):
            raise ValueError("Kilo config 'provider.ollama' must be an object")
        ollama["baseURL"] = base_url.rstrip("/")

        model_id = model.removeprefix("ollama/") if model.startswith("ollama/") else model
        data["model"] = f"ollama/{model_id}"

        if context is not None or output is not None or tool_call is not None:
            models = ollama.setdefault("models", {})
            if not isinstance(models, dict):
                raise ValueError("Kilo config 'provider.ollama.models' must be an object")
            entry = models.setdefault(model_id, {})
            if not isinstance(entry, dict):
                raise ValueError(f"Kilo config model entry must be an object: {model_id}")
            entry.setdefault("name", model_id)
            if tool_call is not None:
                entry["tool_call"] = bool(tool_call)
            limit = entry.setdefault("limit", {})
            if not isinstance(limit, dict):
                raise ValueError(f"Kilo config model limit must be an object: {model_id}")
            if context is not None:
                limit["context"] = int(context)
            if output is not None:
                limit["output"] = int(output)

        changed = json.dumps(data, sort_keys=True) != before
        if not changed:
            return KiloConfigChange(path=self.path, changed=False)
        return self.save(data, allow_sidecar_for_jsonc=allow_sidecar_for_jsonc)

    def list_mcp_servers(self) -> dict[str, Any]:
        """Return configured MCP servers from Kilo config."""
        try:
            data = self.load()
        except Exception:
            return {}
        mcp = data.get("mcp")
        if not isinstance(mcp, dict):
            return {}
        return {str(k): v for k, v in mcp.items() if isinstance(v, dict)}

    def upsert_mcp_server(
        self,
        name: str,
        config: dict[str, Any],
        *,
        allow_sidecar_for_jsonc: bool = False,
    ) -> KiloConfigChange:
        clean_name = name.strip()
        if not clean_name:
            raise ValueError("MCP server name is required")
        if not isinstance(config, dict):
            raise ValueError("MCP server config must be an object")
        data = self.load()
        before = json.dumps(data, sort_keys=True)
        mcp = data.setdefault("mcp", {})
        if not isinstance(mcp, dict):
            raise ValueError("Kilo config 'mcp' must be an object")
        mcp[clean_name] = dict(config)
        if json.dumps(data, sort_keys=True) == before:
            return KiloConfigChange(path=self.path, changed=False)
        return self.save(data, allow_sidecar_for_jsonc=allow_sidecar_for_jsonc)

    def remove_mcp_server(
        self,
        name: str,
        *,
        allow_sidecar_for_jsonc: bool = False,
    ) -> KiloConfigChange:
        clean_name = name.strip()
        data = self.load()
        mcp = data.get("mcp")
        if not isinstance(mcp, dict) or clean_name not in mcp:
            return KiloConfigChange(path=self.path, changed=False)
        mcp.pop(clean_name, None)
        return self.save(data, allow_sidecar_for_jsonc=allow_sidecar_for_jsonc)

    def set_provider_config(
        self,
        provider_id: str,
        settings: dict[str, Any],
        *,
        set_default_model: str = "",
        allow_sidecar_for_jsonc: bool = False,
    ) -> KiloConfigChange:
        clean_id = provider_id.strip()
        if not clean_id:
            raise ValueError("Provider ID is required")
        data = self.load()
        before = json.dumps(data, sort_keys=True)
        provider = data.setdefault("provider", {})
        if not isinstance(provider, dict):
            raise ValueError("Kilo config 'provider' must be an object")
        entry = provider.setdefault(clean_id, {})
        if not isinstance(entry, dict):
            raise ValueError(f"Kilo config 'provider.{clean_id}' must be an object")
        for key, value in settings.items():
            entry[key] = value
        if set_default_model.strip():
            data["model"] = set_default_model.strip()
        if json.dumps(data, sort_keys=True) == before:
            return KiloConfigChange(path=self.path, changed=False)
        return self.save(data, allow_sidecar_for_jsonc=allow_sidecar_for_jsonc)


def discover_rules(project_root: Path | None = None) -> list[dict[str, str]]:
    """Discover Kilo/AGENTS rule files from project and global config locations."""
    found: list[dict[str, str]] = []
    seen: set[Path] = set()

    def _add(scope: str, path: Path) -> None:
        try:
            resolved = path.resolve()
        except OSError:
            resolved = path
        if resolved in seen or not path.is_file():
            return
        seen.add(resolved)
        try:
            content = path.read_text(encoding="utf-8", errors="replace").strip()
        except OSError:
            content = ""
        first_line = next((ln.strip() for ln in content.splitlines() if ln.strip()), "")
        found.append(
            {
                "scope": scope,
                "name": path.name,
                "path": str(path),
                "preview": first_line[:120],
            }
        )

    if project_root is not None:
        _add("project", project_root / ".kilorules")
        _add("project", project_root / "AGENTS.md")
        rules_dir = project_root / ".kilocode" / "rules"
        if rules_dir.is_dir():
            for child in sorted(rules_dir.glob("*.md")):
                _add("project", child)

    global_base = Path.home() / ".config" / "kilo"
    _add("global", global_base / "AGENTS.md")
    global_rules = global_base / "rules"
    if global_rules.is_dir():
        for child in sorted(global_rules.glob("*.md")):
            _add("global", child)

    return found


def discover_skills(project_root: Path | None = None) -> list[dict[str, str]]:
    """Discover Kilo/AGENTS SKILL.md definitions from project and global config locations."""
    found: list[dict[str, str]] = []
    seen: set[Path] = set()

    def _scan_dir(scope: str, skills_dir: Path) -> None:
        if not skills_dir.is_dir():
            return
        for child in sorted(skills_dir.iterdir(), key=lambda p: p.name.lower()):
            if not child.is_dir():
                continue
            skill_md = child / "SKILL.md"
            if not skill_md.is_file():
                continue
            try:
                resolved = skill_md.resolve()
            except OSError:
                resolved = skill_md
            if resolved in seen:
                continue
            seen.add(resolved)
            try:
                raw = skill_md.read_text(encoding="utf-8", errors="replace")
            except OSError:
                raw = ""
            name = child.name
            description = ""
            lines = raw.splitlines()
            if lines and lines[0].strip() == "---":
                for ln in lines[1:40]:
                    stripped = ln.strip()
                    if stripped == "---":
                        break
                    if stripped.startswith("name:"):
                        val = stripped[5:].strip().strip("\"'")
                        if val:
                            name = val
                    elif stripped.startswith("description:"):
                        val = stripped[12:].strip().strip("\"'")
                        if val:
                            description = val
            if not description:
                for ln in lines:
                    s = ln.strip()
                    if s and not s.startswith("---") and not s.startswith("#"):
                        description = s[:140]
                        break
            found.append(
                {
                    "scope": scope,
                    "name": name,
                    "description": description[:160],
                    "path": str(skill_md),
                }
            )

    if project_root is not None:
        _scan_dir("project", project_root / ".kilocode" / "skills")
        _scan_dir("project", project_root / ".agents" / "skills")

    _scan_dir("global", Path.home() / ".config" / "kilo" / "skills")
    return found


def read_rule_file(path: Path) -> str:
    """Safely read a Kilo/AGENTS rule file."""
    if not path.is_file():
        return ""
    return path.read_text(encoding="utf-8", errors="replace")


def save_rule_file(path: Path, content: str) -> Path:
    """Atomically write a Kilo/AGENTS rule file with parent directory creation."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(content, encoding="utf-8")
    os.replace(tmp, path)
    return path


def inspect_effective_ollama(
    project_root: Path | None = None,
    *,
    expected_model: str = "",
    expected_base_url: str = DEFAULT_OLLAMA_V1,
) -> dict[str, Any]:
    """Inspect both project and global Kilo configs for local Ollama readiness."""
    global_path = default_global_config_path()
    global_state = KiloConfigManager(global_path).inspect_local_ollama()
    project_state: dict[str, Any] = {}
    if project_root is not None:
        proj_path = default_project_config_path(project_root)
        project_state = KiloConfigManager(proj_path).inspect_local_ollama()

    want_model = (
        expected_model
        if not expected_model or expected_model.startswith("ollama/")
        else f"ollama/{expected_model}"
    )
    want_base = expected_base_url.rstrip("/")

    def _matches(state: dict[str, Any]) -> bool:
        if not state or not state.get("exists") or state.get("error"):
            return False
        actual_base = str(state.get("base_url") or "").rstrip("/")
        if actual_base != want_base:
            return False
        if not want_model:
            return bool(state.get("has_ollama_provider"))
        actual_model = str(state.get("model") or "")
        registered = state.get("registered_models") or []
        short_name = want_model.removeprefix("ollama/")
        return actual_model == want_model or short_name in registered

    project_ok = _matches(project_state)
    global_ok = _matches(global_state)
    if project_ok:
        effective = "project"
        active_state = project_state
    elif global_ok:
        effective = "global"
        active_state = global_state
    elif project_state.get("exists"):
        effective = "project"
        active_state = project_state
    elif global_state.get("exists"):
        effective = "global"
        active_state = global_state
    else:
        effective = "none"
        active_state = project_state or global_state

    return {
        "configured": project_ok or global_ok,
        "effective_scope": effective,
        "project": project_state,
        "global": global_state,
        "active": active_state,
    }


def _strip_json_comments(text: str) -> str:
    out: list[str] = []
    i = 0
    in_str = False
    escape = False
    line_comment = False
    block_comment = False
    while i < len(text):
        ch = text[i]
        nxt = text[i + 1] if i + 1 < len(text) else ""
        if line_comment:
            if ch in "\r\n":
                line_comment = False
                out.append(ch)
            i += 1
            continue
        if block_comment:
            if ch == "*" and nxt == "/":
                block_comment = False
                i += 2
            else:
                i += 1
            continue
        if in_str:
            out.append(ch)
            if escape:
                escape = False
            elif ch == "\\":
                escape = True
            elif ch == '"':
                in_str = False
            i += 1
            continue
        if ch == '"':
            in_str = True
            out.append(ch)
            i += 1
            continue
        if ch == "/" and nxt == "/":
            line_comment = True
            i += 2
            continue
        if ch == "/" and nxt == "*":
            block_comment = True
            i += 2
            continue
        out.append(ch)
        i += 1
    return "".join(out)
