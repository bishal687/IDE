from __future__ import annotations

import os
import shutil
from pathlib import Path

import pytest


def _ollama_ready(model: str) -> bool:
    if shutil.which("ollama") is None:
        return False
    try:
        import httpx

        r = httpx.get("http://127.0.0.1:11434/api/tags", timeout=2.0)
        r.raise_for_status()
        names = {m.get("name") for m in (r.json() or {}).get("models", []) if isinstance(m, dict)}
        return model in names
    except Exception:
        return False


def _kilo_ready() -> bool:
    return shutil.which("kilo") is not None


@pytest.mark.skipif(
    os.environ.get("KALI_KILO_OLLAMA_SMOKE") != "1",
    reason="Set KALI_KILO_OLLAMA_SMOKE=1 to run real Kilo ACP + Ollama smoke test.",
)
def test_kilo_acp_ollama_smoke_prompt() -> None:
    model = os.environ.get("KALI_KILO_OLLAMA_MODEL", "qwen2.5-coder:3b")
    if not _kilo_ready():
        pytest.skip("kilo CLI not found")
    if not _ollama_ready(model):
        pytest.skip(f"Ollama not reachable or model missing: {model}")

    from aura.integrations.kilo_acp import KiloACPClient
    from aura.integrations.kilo_config import KiloConfigManager, default_project_config_path

    cwd = str(Path(__file__).resolve().parents[2])
    mgr = KiloConfigManager(default_project_config_path(Path(cwd)))
    mgr.ensure_local_ollama(
        model=model,
        base_url="http://127.0.0.1:11434/v1",
        context=32768,
        output=8192,
        tool_call=True,
        allow_sidecar_for_jsonc=True,
    )

    client = KiloACPClient()
    events: list[str] = []
    client.on_event = lambda e: events.append(type(e).__name__)
    try:
        client.connect(cwd)
        client.initialize()
        session = client.create_session(cwd)
        sid = session.get("sessionId")
        assert isinstance(sid, str) and sid
        client.set_model(sid, f"ollama/{model}")
        result = client.send_prompt(sid, "Reply with exactly: OK")
        assert result.exit_code == 0
        assert result.stop_reason == "end_turn"
        assert events  # streamed ACP updates
    finally:
        try:
            client.close()
        except Exception:
            pass
