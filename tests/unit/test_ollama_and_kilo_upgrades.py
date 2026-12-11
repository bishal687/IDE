from __future__ import annotations

import asyncio
import json
from pathlib import Path

import pytest

from aura.agent.modes import MODES, SPECIALIZED_ROLES, get_role_preset
from aura.agent.runtime import AgentRuntime
from aura.ai.base import ChatMessage, StreamChunk
from aura.ai.model_manager import ModelManager
from aura.ai.providers.ollama import OllamaProvider
from aura.ai.providers.ollama_openai import OllamaOpenAICompatProvider
from aura.core.config import AppConfig
from aura.integrations.kilo_acp import AgentThoughtDelta, KiloACPClient
from aura.integrations.kilo_config import KiloConfigManager, discover_rules
from aura.integrations.ollama_runtime import OllamaRuntimeManager
from aura.tools.agent_tools import ToolRegistry
from aura.ui.widgets.chat_markdown import prose_to_html, split_markdown_segments


def test_ollama_provider_preserves_tool_metadata_on_format() -> None:
    provider = OllamaProvider()
    formatted = provider._format_messages(
        [
            ChatMessage(
                role="assistant",
                content="",
                tool_calls=[{"id": "call_1", "type": "function", "function": {"name": "read_file", "arguments": {"path": "a.py"}}}],
            ),
            ChatMessage(role="tool", content="print(1)", name="read_file", tool_call_id="call_1"),
        ]
    )
    assert formatted[0]["tool_calls"][0]["function"]["name"] == "read_file"
    assert formatted[1]["name"] == "read_file"
    assert formatted[1]["tool_call_id"] == "call_1"


def test_ollama_openai_compat_stream_reassembles_split_tool_calls(monkeypatch) -> None:
    lines = [
        'data: {"choices":[{"delta":{"tool_calls":[{"index":0,"id":"tc_1","function":{"name":"read_","arguments":"{\\"pa"}}]},"finish_reason":null}]}',
        'data: {"choices":[{"delta":{"tool_calls":[{"index":0,"function":{"name":"file","arguments":"th\\":\\"x.py\\"}"}}]},"finish_reason":"tool_calls"}]}',
        "data: [DONE]",
    ]

    class FakeStreamResponse:
        def raise_for_status(self) -> None:
            return None

        async def aiter_lines(self):
            for ln in lines:
                yield ln

        async def __aenter__(self):
            return self

        async def __aexit__(self, exc_type, exc, tb):
            return False

    class FakeAsyncClient:
        def __init__(self, *args, **kwargs) -> None:
            pass

        def stream(self, method: str, url: str, **kwargs):
            return FakeStreamResponse()

        async def __aenter__(self):
            return self

        async def __aexit__(self, exc_type, exc, tb):
            return False

    monkeypatch.setattr("aura.ai.providers.ollama_openai.httpx.AsyncClient", FakeAsyncClient)

    async def _collect() -> list[StreamChunk]:
        p = OllamaOpenAICompatProvider("http://127.0.0.1:11434")
        return [
            chunk
            async for chunk in p.chat(
                [ChatMessage(role="user", content="read x.py")],
                model="qwen2.5-coder:7b",
                tools=[{"type": "function", "function": {"name": "read_file"}}],
            )
        ]

    chunks = asyncio.run(_collect())
    final = [c for c in chunks if c.done][-1]
    assert len(final.tool_calls) == 1
    assert final.tool_calls[0]["id"] == "tc_1"
    assert final.tool_calls[0]["function"]["name"] == "read_file"
    assert final.tool_calls[0]["function"]["arguments"] == '{"path":"x.py"}'


def test_model_manager_resolves_role_and_injects_ollama_options(monkeypatch) -> None:
    cfg = AppConfig()
    cfg.ai.provider = "ollama"
    cfg.ai.model_name = "qwen2.5-coder:3b"
    cfg.ai.role_code_review = "qwen2.5-coder:14b"
    cfg.ai.ollama_context_tokens = 16384
    cfg.ai.ollama_output_tokens = 4096
    mm = ModelManager(cfg)

    captured: dict[str, object] = {}

    class StubProvider:
        async def chat(self, messages, *, model, temperature=0.2, tools=None, stream=True, options=None, keep_alive=None):
            captured["model"] = model
            captured["options"] = options
            captured["keep_alive"] = keep_alive
            yield StreamChunk(delta="ok", done=True)

    monkeypatch.setattr("aura.ai.model_manager.OllamaProvider", lambda *a, **kw: StubProvider())

    async def _run() -> str:
        out = ""
        async for ch in mm.chat([ChatMessage(role="user", content="hi")], role="code_review", keep_alive="15m"):
            out += ch.delta
        return out

    assert asyncio.run(_run()) == "ok"
    assert captured["model"] == "qwen2.5-coder:14b"
    assert captured["options"] == {"num_ctx": 16384, "num_predict": 4096}
    assert captured["keep_alive"] == "15m"


def test_format_running_models_displays_vram_and_size() -> None:
    text = OllamaRuntimeManager.format_running_models(
        [
            {
                "name": "qwen2.5-coder:7b",
                "size": 4 * 1024**3,
                "size_vram": 3 * 1024**3,
                "expires_at": "2026-12-10T19:15:00Z",
            }
        ]
    )
    assert "qwen2.5-coder:7b" in text
    assert "4.0 GB" in text
    assert "75% VRAM" in text
    assert "exp 2026-12-10 19:15:00" in text


def test_kilo_config_mcp_crud_and_rule_discovery(tmp_path: Path, monkeypatch) -> None:
    home = tmp_path / "home"
    (home / ".config" / "kilo" / "rules").mkdir(parents=True)
    (home / ".config" / "kilo" / "AGENTS.md").write_text("# Global agents\n", encoding="utf-8")
    (home / ".config" / "kilo" / "rules" / "style.md").write_text("Use strict typing\n", encoding="utf-8")
    monkeypatch.setattr(Path, "home", lambda: home)

    proj = tmp_path / "repo"
    (proj / ".kilocode" / "rules").mkdir(parents=True)
    (proj / ".kilorules").write_text("Project rule 1\n", encoding="utf-8")
    (proj / ".kilocode" / "rules" / "tests.md").write_text("Write pytest tests\n", encoding="utf-8")

    rules = discover_rules(proj)
    names = [r["name"] for r in rules]
    assert ".kilorules" in names
    assert "tests.md" in names
    assert "AGENTS.md" in names
    assert "style.md" in names

    cfg_path = proj / ".kilocode" / "kilo.json"
    mgr = KiloConfigManager(cfg_path)
    change = mgr.upsert_mcp_server("fs", {"type": "local", "command": ["npx", "mcp-fs"], "enabled": True})
    assert change.changed is True
    assert "fs" in mgr.list_mcp_servers()
    rem = mgr.remove_mcp_server("fs")
    assert rem.changed is True
    assert "fs" not in mgr.list_mcp_servers()


def test_kilo_acp_thought_delta_and_fork_updates_session(monkeypatch) -> None:
    client = KiloACPClient()
    events = client._map_update("sess_1", {"sessionUpdate": "agent_thought_chunk", "content": {"text": "Checking types"}})
    assert len(events) == 1
    assert isinstance(events[0], AgentThoughtDelta)
    assert events[0].text == "Checking types"

    monkeypatch.setattr(client, "request", lambda method, params=None, timeout=30.0: {"sessionId": "sess_fork_2"})
    res = client.fork_session("sess_1")
    assert res["sessionId"] == "sess_fork_2"
    assert client.current_session_id == "sess_fork_2"


def test_agent_modes_contract_and_role_helpers(tmp_path: Path, monkeypatch) -> None:
    assert set(MODES) == {"code", "plan", "ask", "debug"}
    assert {"architect", "orchestrator", "review", "docs"}.issubset(set(SPECIALIZED_ROLES))
    assert get_role_preset("review").name == "review"

    cfg = AppConfig()
    mm = ModelManager(cfg)

    async def fake_chat(messages, *, role=None, **kwargs):
        yield StreamChunk(delta=f"role={role};len={len(messages)}", done=True)

    monkeypatch.setattr(mm, "chat", fake_chat)
    rt = AgentRuntime(mm, ToolRegistry(tmp_path), cfg)
    enhanced = asyncio.run(rt.enhance_prompt("fix bug"))
    review = asyncio.run(rt.review_code("app.py", "def f(): pass"))
    docs = asyncio.run(rt.generate_docs("app.py", "def f(): pass"))
    assert "role=prompt_enhancement" in enhanced
    assert "role=code_review" in review
    assert "role=documentation" in docs


def test_chat_markdown_segmentation_and_xss_escaping() -> None:
    md = "Hello **world** `<script>alert(1)</script>`\n\n```python\nprint(1)\n```\n\n```bash\necho streaming"
    segs = split_markdown_segments(md)
    assert segs[0][0] == "prose"
    assert segs[1] == ("code", "python", "print(1)")
    assert segs[2] == ("code", "bash", "echo streaming")

    html = prose_to_html("<img src=x onerror=alert(1)> **bold** `code`")
    assert "<script" not in html
    assert "<img" not in html
    assert "&lt;img" in html
    assert "<b>bold</b>" in html
