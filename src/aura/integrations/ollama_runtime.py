"""Managed local Ollama runtime/service integration.

This module owns detection, health checks, and Kali-managed start/stop/restart
of a local Ollama server. It does not install Ollama silently and does not
terminate processes it did not start/adopt without an explicit caller decision.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any
from urllib.error import URLError
from urllib.request import Request, urlopen
from uuid import uuid4

from aura.core.config import data_dir

DEFAULT_OLLAMA_BASE_URL = "http://127.0.0.1:11434"


def _now() -> float:
    return time.time()


def _normalize_base_url(base_url: str | None) -> str:
    url = (base_url or DEFAULT_OLLAMA_BASE_URL).strip().rstrip("/")
    if not url:
        url = DEFAULT_OLLAMA_BASE_URL
    # Accept OpenAI-compatible /v1 config values but use Ollama root for /api/*.
    if url.lower().endswith("/v1"):
        url = url[:-3].rstrip("/")
    return url or DEFAULT_OLLAMA_BASE_URL


@dataclass
class OllamaRuntimeStatus:
    installed: bool = False
    executable: str = ""
    version: str = ""
    service_running: bool = False
    api_reachable: bool = False
    base_url: str = DEFAULT_OLLAMA_BASE_URL
    models: list[dict[str, Any]] = field(default_factory=list)
    running_models: list[dict[str, Any]] = field(default_factory=list)
    managed_by_kali: bool = False
    managed_pid: int | None = None
    error: str = ""
    checked_at: float = 0.0

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


class OllamaRuntimeManager:
    """Detect and manage a local Ollama runtime."""

    def __init__(
        self,
        base_url: str = DEFAULT_OLLAMA_BASE_URL,
        *,
        state_path: Path | None = None,
        command_runner: Any = None,
    ) -> None:
        self.base_url = _normalize_base_url(base_url)
        self.state_path = state_path or (data_dir() / "ollama_runtime.json")
        self._command_runner = command_runner
        self._managed_process: subprocess.Popen | None = None

    def set_base_url(self, base_url: str) -> str:
        """Update and normalize the Ollama endpoint URL."""
        self.base_url = _normalize_base_url(base_url)
        return self.base_url

    # -- detection -----------------------------------------------------
    def detect_executable(self) -> str:
        return shutil.which("ollama") or ""

    def detect_version(self, executable: str = "") -> str:
        exe = executable or self.detect_executable()
        if not exe:
            return ""
        try:
            proc = self._run_command([exe, "--version"], timeout=10)
        except Exception:
            return ""
        text = ((proc.stdout or "") + "\n" + (proc.stderr or "")).strip()
        for line in text.splitlines():
            line = line.strip()
            if line:
                return line
        return ""

    def api_version(self) -> dict[str, Any] | None:
        return self._get_json("/api/version")

    def list_models(self) -> list[dict[str, Any]]:
        data = self._get_json("/api/tags") or {}
        models = data.get("models")
        return models if isinstance(models, list) else []

    def list_running_models(self) -> list[dict[str, Any]]:
        data = self._get_json("/api/ps") or {}
        models = data.get("models")
        return models if isinstance(models, list) else []

    def status(self) -> OllamaRuntimeStatus:
        exe = self.detect_executable()
        api = self.api_version()
        models = self.list_models() if api is not None else []
        running = self.list_running_models() if api is not None else []
        managed = self._load_state()
        managed_pid = managed.get("pid") if managed.get("owned_by_kali") else None
        managed_alive = bool(managed_pid and _pid_alive(int(managed_pid)))
        return OllamaRuntimeStatus(
            installed=bool(exe),
            executable=exe,
            version=self.detect_version(exe) if exe else "",
            service_running=api is not None or managed_alive,
            api_reachable=api is not None,
            base_url=self.base_url,
            models=models,
            running_models=running,
            managed_by_kali=managed_alive and bool(managed.get("owned_by_kali")),
            managed_pid=int(managed_pid) if managed_alive and managed_pid else None,
            checked_at=_now(),
        )

    # -- lifecycle -----------------------------------------------------
    def start(self, *, wait_seconds: float = 8.0) -> OllamaRuntimeStatus:
        current = self.status()
        if current.api_reachable:
            return current
        if not current.executable:
            current.error = "Ollama is not installed or not in PATH."
            return current

        proc = subprocess.Popen(
            [current.executable, "serve"],
            cwd=str(Path.home()),
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            env=os.environ.copy(),
            creationflags=getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0) if os.name == "nt" else 0,
            start_new_session=os.name != "nt",
        )
        self._managed_process = proc
        self._save_state({"pid": proc.pid, "owned_by_kali": True, "base_url": self.base_url, "started_at": _now()})
        deadline = time.monotonic() + wait_seconds
        while time.monotonic() < deadline:
            if self.api_version() is not None:
                return self.status()
            if proc.poll() is not None:
                st = self.status()
                st.error = f"Ollama process exited early (code {proc.returncode})."
                return st
            time.sleep(0.25)
        st = self.status()
        if not st.api_reachable:
            st.error = "Ollama was started but the local API did not become reachable."
        return st

    def stop(self, *, force: bool = False, confirmed: bool = False) -> OllamaRuntimeStatus:
        """Stop the Kali-managed Ollama process.

        A stop without ``force`` requires ``confirmed``; it is never performed
        silently. ``force`` escalates the termination signal.
        """
        managed = self._load_state()
        pid = managed.get("pid")
        owned = bool(managed.get("owned_by_kali"))
        if not owned or not pid:
            st = self.status()
            st.error = "No Kali-managed Ollama process to stop."
            return st
        if not _pid_alive(int(pid)):
            self._clear_state()
            return self.status()
        if not force and not confirmed:
            st = self.status()
            st.error = "Stopping the managed Ollama service requires confirmation."
            return st
        _terminate_pid(int(pid), force=force)
        self._clear_state()
        return self.status()

    def restart(self) -> OllamaRuntimeStatus:
        self.stop(force=True)
        time.sleep(0.5)
        return self.start()

    # -- model operations ----------------------------------------------
    def show_model(self, name: str) -> dict[str, Any]:
        data = self._post_json("/api/show", {"model": name})
        return data if isinstance(data, dict) else {}

    def delete_model(self, name: str) -> dict[str, Any]:
        return self._delete_json("/api/delete", {"model": name})

    def copy_model(self, source: str, destination: str) -> dict[str, Any]:
        """Duplicate or alias a local model via /api/copy."""
        res = self._post_json("/api/copy", {"source": source, "destination": destination})
        if not res:
            return {"ok": True, "source": source, "destination": destination}
        return res

    def create_model(
        self,
        name: str,
        *,
        from_model: str = "",
        system: str = "",
        template: str = "",
        parameters: dict[str, Any] | None = None,
        modelfile: str = "",
    ) -> dict[str, Any]:
        """Create a custom local Ollama model via /api/create."""
        payload: dict[str, Any] = {"model": name, "stream": False}
        if modelfile.strip():
            # Parse common Modelfile directives or pass raw modelfile for compatibility.
            payload["modelfile"] = modelfile
            for line in modelfile.splitlines():
                stripped = line.strip()
                if stripped.upper().startswith("FROM ") and not from_model:
                    from_model = stripped[5:].strip()
        if from_model:
            payload["from"] = from_model
        if system:
            payload["system"] = system
        if template:
            payload["template"] = template
        if parameters:
            payload["parameters"] = parameters
        return self._post_json("/api/create", payload)

    def embed(self, model: str, inputs: str | list[str]) -> dict[str, Any]:
        """Generate vector embeddings via /api/embed."""
        return self._post_json("/api/embed", {"model": model, "input": inputs})

    def unload_model(self, name: str) -> dict[str, Any]:
        """Request Ollama to unload a model from memory (keep_alive=0)."""
        # /api/generate with empty prompt is the documented unload path.
        return self._post_json("/api/generate", {"model": name, "prompt": "", "keep_alive": 0})

    def load_model(
        self,
        name: str,
        *,
        keep_alive: str = "10m",
        num_ctx: int | None = None,
    ) -> dict[str, Any]:
        """Ask Ollama to load a model into memory (may consume RAM/VRAM).

        Uses an empty prompt; caller must confirm before invoking.
        """
        payload: dict[str, Any] = {"model": name, "prompt": "", "keep_alive": keep_alive}
        if isinstance(num_ctx, int) and num_ctx > 0:
            payload["options"] = {"num_ctx": num_ctx}
        return self._post_json("/api/generate", payload)

    def smoke_test(self, name: str, *, prompt: str = "Reply with the word OK only.") -> dict[str, Any]:
        """Run a minimal local generation. This may load the model into memory."""
        return self._post_json(
            "/api/generate",
            {"model": name, "prompt": prompt, "stream": False, "options": {"num_predict": 16}},
        )

    @staticmethod
    def format_running_models(running_models: list[dict[str, Any]]) -> str:
        """Format /api/ps entries with RAM/VRAM usage and expiry info."""
        if not running_models:
            return "none reported"
        parts: list[str] = []
        for m in running_models:
            if not isinstance(m, dict):
                continue
            name = str(m.get("name") or m.get("model") or "").strip()
            if not name:
                continue
            size = m.get("size")
            vram = m.get("size_vram")
            meta: list[str] = []
            if isinstance(size, int) and size > 0:
                meta.append(f"{size / (1024 ** 3):.1f} GB")
            if isinstance(vram, int) and isinstance(size, int) and size > 0:
                pct = int(round((vram / size) * 100))
                meta.append(f"{pct}% VRAM")
            expires = str(m.get("expires_at") or "").strip()
            if expires:
                meta.append(f"exp {expires[:19].replace('T', ' ')}")
            parts.append(f"{name} ({', '.join(meta)})" if meta else name)
        return ", ".join(parts) if parts else "reported but unnamed"


    def pull_model(
        self,
        name: str,
        *,
        on_progress: Any = None,
        should_cancel: Any = None,
    ) -> list[dict[str, Any]]:
        """Blocking pull that streams progress events.

        ``on_progress(event_dict)`` is called for each event.
        ``should_cancel()`` may return True to stop reading and close the connection.
        Caller should run off the UI thread.
        """
        events: list[dict[str, Any]] = []
        req = Request(
            f"{self.base_url}/api/pull",
            data=json.dumps({"model": name, "stream": True}).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urlopen(req, timeout=300) as resp:
            for raw in resp:
                if should_cancel is not None and should_cancel():
                    return events
                line = raw.decode("utf-8", errors="replace").strip()
                if not line:
                    continue
                try:
                    evt = json.loads(line)
                except Exception:
                    continue
                if isinstance(evt, dict):
                    events.append(evt)
                    if on_progress is not None:
                        on_progress(evt)
        return events

    def recover_managed_state(self) -> dict[str, Any]:
        """Report/adopt/clear stale managed-process state.

        Returns a dict with keys: state, pid, alive, owned_by_kali, adopted, cleared.
        Does not terminate external processes.
        """
        state = self._load_state()
        pid = state.get("pid")
        owned = bool(state.get("owned_by_kali"))
        result = {
            "state": state,
            "pid": pid,
            "alive": False,
            "owned_by_kali": owned,
            "adopted": False,
            "cleared": False,
        }
        if not pid:
            return result
        alive = _pid_alive(int(pid))
        result["alive"] = alive
        if owned and not alive:
            # stale Kali-managed state
            self._clear_state()
            result["cleared"] = True
        return result

    def adopt_running_service(self) -> dict[str, Any]:
        """Mark current external Ollama service as observed (not owned).

        Kali never claims ownership of an unknown process; this only records
        that a reachable service was detected for UX continuity.
        """
        st = self.status()
        record = {
            "pid": None,
            "owned_by_kali": False,
            "base_url": self.base_url,
            "observed_at": _now(),
            "api_reachable": st.api_reachable,
            "external": True,
        }
        self._save_state(record)
        return record

    # -- internals -----------------------------------------------------
    def _run_command(self, args: list[str], timeout: float = 10) -> subprocess.CompletedProcess:
        if self._command_runner is not None:
            return self._command_runner(args, timeout=timeout)
        return subprocess.run(
            args,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            check=False,
        )

    def _get_json(self, path: str) -> dict[str, Any] | None:
        try:
            req = Request(f"{self.base_url}{path}", headers={"Accept": "application/json"})
            with urlopen(req, timeout=3) as resp:
                data = json.loads(resp.read().decode("utf-8", errors="replace"))
            return data if isinstance(data, dict) else {"data": data}
        except Exception:
            return None

    def _post_json(self, path: str, payload: dict[str, Any]) -> dict[str, Any]:
        req = Request(
            f"{self.base_url}{path}",
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json", "Accept": "application/json"},
            method="POST",
        )
        try:
            with urlopen(req, timeout=120) as resp:
                raw = resp.read().decode("utf-8", errors="replace")
        except Exception as exc:
            return {"error": str(exc)}
        try:
            data = json.loads(raw) if raw.strip() else {}
        except Exception:
            data = {"raw": raw}
        return data if isinstance(data, dict) else {"data": data}

    def _delete_json(self, path: str, payload: dict[str, Any]) -> dict[str, Any]:
        req = Request(
            f"{self.base_url}{path}",
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json", "Accept": "application/json"},
            method="DELETE",
        )
        try:
            with urlopen(req, timeout=30) as resp:
                raw = resp.read().decode("utf-8", errors="replace")
        except URLError as exc:
            return {"error": str(exc)}
        try:
            data = json.loads(raw) if raw.strip() else {"ok": True}
        except Exception:
            data = {"ok": True, "raw": raw}
        return data if isinstance(data, dict) else {"data": data}

    def _load_state(self) -> dict[str, Any]:
        if self.state_path is None or not self.state_path.exists():
            return {}
        try:
            return json.loads(self.state_path.read_text(encoding="utf-8"))
        except Exception:
            return {}

    def _save_state(self, state: dict[str, Any]) -> None:
        if self.state_path is None:
            return
        self.state_path.parent.mkdir(parents=True, exist_ok=True)
        tmp_path = self.state_path.with_name(f"{self.state_path.name}.{uuid4().hex}.tmp")
        try:
            tmp_path.write_text(json.dumps(state, indent=2), encoding="utf-8")
            os.replace(tmp_path, self.state_path)
        except OSError:
            try:
                tmp_path.unlink()
            except OSError:
                pass

    def _clear_state(self) -> None:
        if self.state_path is None:
            return
        try:
            if self.state_path.exists():
                self.state_path.unlink()
        except OSError:
            pass


def _pid_alive(pid: int) -> bool:
    if pid <= 0:
        return False
    if os.name == "nt":
        try:
            proc = subprocess.run(
                ["tasklist", "/FI", f"PID eq {pid}", "/FO", "CSV", "/NH"],
                capture_output=True,
                text=True,
                timeout=5,
                check=False,
            )
            out = (proc.stdout or "").strip()
            return bool(out) and "INFO:" not in out.upper() and str(pid) in out
        except Exception:
            return False
    try:
        os.kill(pid, 0)
        return True
    except OSError:
        return False


def _terminate_pid(pid: int, *, force: bool = False) -> None:
    if os.name == "nt":
        subprocess.run(["taskkill", "/PID", str(pid), "/T", "/F"], capture_output=True, timeout=10, check=False)
        return
    try:
        os.kill(pid, 9 if force else 15)
    except OSError:
        return
