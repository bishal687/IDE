"""Unit tests for the upgraded Python IDE features (Ollama, Kilo rules, agent roles/tools, theme)."""
from __future__ import annotations

import asyncio
import json
import subprocess
import sys
import tempfile
import types
import unittest
from contextlib import asynccontextmanager
from pathlib import Path
from unittest.mock import patch

try:
    import httpx  # noqa: F401
except ModuleNotFoundError:
    _httpx_stub = types.ModuleType("httpx")
    _httpx_stub.AsyncClient = object  # type: ignore[attr-defined]
    _httpx_stub.Client = object  # type: ignore[attr-defined]
    _httpx_stub.HTTPError = Exception  # type: ignore[attr-defined]
    sys.modules["httpx"] = _httpx_stub

try:
    import platformdirs  # noqa: F401
except ModuleNotFoundError:
    _pd_stub = types.ModuleType("platformdirs")
    _pd_stub.user_config_dir = lambda app="", author="", **kw: str(Path(tempfile.gettempdir()) / (app or "kali_cfg"))  # type: ignore[attr-defined]
    _pd_stub.user_data_dir = lambda app="", author="", **kw: str(Path(tempfile.gettempdir()) / (app or "kali_data"))  # type: ignore[attr-defined]
    _pd_stub.user_config_path = lambda app="", author="", **kw: Path(tempfile.gettempdir()) / (app or "kali_cfg")  # type: ignore[attr-defined]
    _pd_stub.user_data_path = lambda app="", author="", **kw: Path(tempfile.gettempdir()) / (app or "kali_data")  # type: ignore[attr-defined]
    sys.modules["platformdirs"] = _pd_stub

try:
    import pydantic  # noqa: F401
except ModuleNotFoundError:
    _pyd_stub = types.ModuleType("pydantic")

    class _BaseModel:
        def __init__(self, **kwargs):
            for base in reversed(type(self).__mro__):
                for attr, val in getattr(base, "__annotations__", {}).items():
                    if hasattr(base, attr) and attr not in kwargs:
                        v = getattr(base, attr)
                        if isinstance(v, tuple) and len(v) == 2 and v[0] == "__FIELD__":
                            kwargs[attr] = v[1]() if callable(v[1]) else v[1]
                        else:
                            kwargs[attr] = v() if isinstance(v, type) and issubclass(v, _BaseModel) else v
            for k, v in kwargs.items():
                setattr(self, k, v)

        def model_dump(self, *args, **kwargs):
            return dict(self.__dict__)

        @classmethod
        def model_validate(cls, data):
            return cls(**(data or {}))

    def _field(default=None, default_factory=None, **kwargs):
        if default_factory is not None:
            return ("__FIELD__", default_factory)
        return default

    _pyd_stub.BaseModel = _BaseModel  # type: ignore[attr-defined]
    _pyd_stub.Field = _field  # type: ignore[attr-defined]
    sys.modules["pydantic"] = _pyd_stub

try:
    import keyring  # noqa: F401
except ModuleNotFoundError:
    _kr_stub = types.ModuleType("keyring")
    _kr_stub.get_password = lambda *a, **kw: None  # type: ignore[attr-defined]
    _kr_stub.set_password = lambda *a, **kw: None  # type: ignore[attr-defined]
    _kr_stub.delete_password = lambda *a, **kw: None  # type: ignore[attr-defined]
    sys.modules["keyring"] = _kr_stub

from aura.agent.runtime import AgentRuntime
from aura.ai.base import ChatMessage, StreamChunk
from aura.ai.providers.ollama import OllamaProvider
from aura.core.permissions import decide
from aura.core.workspace import WorkspaceManager
from aura.integrations.kilo_config import discover_rules, read_rule_file, save_rule_file
from aura.integrations.ollama_runtime import OllamaRuntimeManager
from aura.tools.agent_tools import AgentTools
from aura.ui.theme.tokens import DARK, LIGHT, RADIUS, build_qss


class _FakeModelManager:
    def __init__(self, chunks: list[StreamChunk] | None = None, fail: bool = False) -> None:
        self.chunks = chunks or []
        self.fail = fail
        self.calls: list[dict] = []

    async def chat(self, messages, **kwargs):
        self.calls.append({"messages": list(messages), **kwargs})
        if self.fail:
            raise RuntimeError("offline")
        for chunk in self.chunks:
            yield chunk


class _FakeStreamResponse:
    def __init__(self, lines: list[str]) -> None:
        self._lines = lines

    def raise_for_status(self) -> None:
        return None

    async def aiter_lines(self):
        for line in self._lines:
            yield line


class _FakeResponse:
    def __init__(self, data: dict) -> None:
        self._data = data

    def raise_for_status(self) -> None:
        return None

    def json(self) -> dict:
        return self._data


class _FakeAsyncClient:
    recorded_payloads: list[dict] = []
    stream_lines: list[str] = []
    post_response: dict = {}

    def __init__(self, *args, **kwargs) -> None:
        pass

    async def __aenter__(self):
        return self

    async def __aexit__(self, exc_type, exc, tb) -> None:
        return None

    async def post(self, url: str, json: dict):
        self.recorded_payloads.append({"url": url, "json": json})
        return _FakeResponse(self.post_response)

    @asynccontextmanager
    async def stream(self, method: str, url: str, json: dict):
        self.recorded_payloads.append({"method": method, "url": url, "json": json})
        yield _FakeStreamResponse(self.stream_lines)


class OllamaProviderThinkingUsageTests(unittest.TestCase):
    def test_split_think_tags_across_partial_boundaries(self) -> None:
        state = {"in_think": False, "buf": ""}
        pieces = [
            "Hello <thi",
            "nk>step 1 ",
            "step 2</thi",
            "nk> world!",
        ]
        vis_parts: list[str] = []
        think_parts: list[str] = []
        for p in pieces:
            v, t = OllamaProvider._split_think_tags(p, state)
            vis_parts.append(v)
            think_parts.append(t)
        self.assertEqual("".join(vis_parts), "Hello  world!")
        self.assertEqual("".join(think_parts), "step 1 step 2")
        self.assertFalse(state["in_think"])
        self.assertEqual(state["buf"], "")

    def test_streaming_chat_emits_thinking_usage_and_options(self) -> None:
        _FakeAsyncClient.recorded_payloads = []
        _FakeAsyncClient.stream_lines = [
            json.dumps({"message": {"thinking": "native ", "content": "<thi"}, "done": False}),
            json.dumps({"message": {"content": "nk>inline</think>Answer"}, "done": False}),
            json.dumps(
                {
                    "message": {"content": "!"},
                    "done": True,
                    "prompt_eval_count": 42,
                    "eval_count": 17,
                }
            ),
        ]

        async def _run():
            provider = OllamaProvider("http://127.0.0.1:11434")
            with patch("aura.ai.providers.ollama.httpx.AsyncClient", _FakeAsyncClient):
                out = []
                async for chunk in provider.chat(
                    [ChatMessage(role="user", content="hi")],
                    model="qwen2.5-coder:7b",
                    temperature=0.4,
                    options={"num_ctx": 16384},
                    keep_alive="15m",
                    stream=True,
                ):
                    out.append(chunk)
                return out

        chunks = asyncio.run(_run())
        self.assertEqual("".join(c.thinking for c in chunks), "native inline")
        self.assertEqual("".join(c.delta for c in chunks), "Answer!")
        self.assertEqual(chunks[-1].prompt_tokens, 42)
        self.assertEqual(chunks[-1].eval_tokens, 17)
        sent = _FakeAsyncClient.recorded_payloads[0]["json"]
        self.assertEqual(sent["options"]["num_ctx"], 16384)
        self.assertEqual(sent["options"]["temperature"], 0.4)
        self.assertEqual(sent["keep_alive"], "15m")

    def test_non_streaming_chat_emits_thinking_and_tokens(self) -> None:
        _FakeAsyncClient.recorded_payloads = []
        _FakeAsyncClient.post_response = {
            "message": {"thinking": "reasoning", "content": "<think>more</think>Final"},
            "prompt_eval_count": 100,
            "eval_count": 25,
        }

        async def _run():
            provider = OllamaProvider("http://127.0.0.1:11434")
            with patch("aura.ai.providers.ollama.httpx.AsyncClient", _FakeAsyncClient):
                return [
                    c
                    async for c in provider.chat(
                        [ChatMessage(role="user", content="hi")],
                        model="qwen3:8b",
                        stream=False,
                    )
                ]

        chunks = asyncio.run(_run())
        self.assertEqual(len(chunks), 1)
        self.assertEqual(chunks[0].thinking, "reasoningmore")
        self.assertEqual(chunks[0].delta, "Final")
        self.assertEqual(chunks[0].prompt_tokens, 100)
        self.assertEqual(chunks[0].eval_tokens, 25)


class GitToolsAndPermissionsTests(unittest.TestCase):
    def test_permissions_allow_git_read_tools_in_supervised_mode(self) -> None:
        self.assertEqual(decide("supervised", "git_status", {}), "allow")
        self.assertEqual(decide("supervised", "git_diff", {"staged": False}), "allow")

    def test_git_tools_non_repo_and_repo(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            ws = WorkspaceManager()
            ws.open(root)
            tools = AgentTools(ws)

            non_repo = tools.git_status()
            self.assertFalse(non_repo["is_repo"])
            self.assertFalse(tools.git_diff()["is_repo"])

            subprocess.run(["git", "init"], cwd=root, check=True, capture_output=True)
            subprocess.run(["git", "config", "user.email", "test@example.com"], cwd=root, check=True, capture_output=True)
            subprocess.run(["git", "config", "user.name", "Test User"], cwd=root, check=True, capture_output=True)
            sample = root / "hello.py"
            sample.write_text("print('v1')\n", encoding="utf-8")
            subprocess.run(["git", "add", "hello.py"], cwd=root, check=True, capture_output=True)
            subprocess.run(["git", "commit", "-m", "init"], cwd=root, check=True, capture_output=True)

            sample.write_text("print('v2')\n", encoding="utf-8")
            status = tools.git_status()
            self.assertTrue(status["is_repo"])
            self.assertEqual(status["count"], 1)
            self.assertEqual(status["entries"][0]["path"], "hello.py")

            diff = tools.git_diff("hello.py")
            self.assertTrue(diff["is_repo"])
            self.assertIn("-print('v1')", diff["diff"])
            self.assertIn("+print('v2')", diff["diff"])


class AgentRuntimeUpgradeTests(unittest.TestCase):
    def _make_runtime(self, root: Path, mm: _FakeModelManager) -> AgentRuntime:
        ws = WorkspaceManager()
        ws.open(root)
        return AgentRuntime(mm, AgentTools(ws))

    def test_roles_fork_export_run_overrides_and_enhance_fallback(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            mm = _FakeModelManager(
                chunks=[
                    StreamChunk(delta="", thinking="checking context"),
                    StreamChunk(delta="Done.", done=True, prompt_tokens=15, eval_tokens=9),
                ]
            )
            rt = self._make_runtime(root, mm)
            session = rt.create_session(mode="code")
            rt.set_role(session.id, "review")
            self.assertEqual(session.role, "review")

            thoughts: list[str] = []
            usages: list[tuple[int, int]] = []
            result = asyncio.run(
                rt.run(
                    session.id,
                    "Review this",
                    on_thought=thoughts.append,
                    on_usage=lambda p, e: usages.append((p, e)),
                    model_override="ollama/qwen2.5-coder:14b",
                    temperature_override=0.1,
                    options_override={"num_ctx": 32768},
                    keep_alive="5m",
                    tools_enabled=False,
                )
            )
            self.assertEqual(result, "Done.")
            self.assertEqual(thoughts, ["checking context"])
            self.assertEqual(usages, [(15, 9)])

            call = mm.calls[0]
            self.assertEqual(call["role"], "code_review")
            self.assertEqual(call["model"], "ollama/qwen2.5-coder:14b")
            self.assertEqual(call["temperature"], 0.1)
            self.assertEqual(call["options"], {"num_ctx": 32768})
            self.assertEqual(call["keep_alive"], "5m")
            self.assertIsNone(call["tools"])

            forked = rt.fork_session(session.id)
            self.assertIsNotNone(forked)
            self.assertNotEqual(forked.id, session.id)
            self.assertEqual(len(forked.messages), len(session.messages))
            self.assertEqual(forked.role, "review")

            md = rt.export_session_markdown(session.id)
            self.assertIn(f"# KALI Session `{session.id}`", md)
            self.assertIn("- Role: review", md)
            self.assertIn("## User", md)
            self.assertIn("Review this", md)
            self.assertIn("## Assistant", md)
            self.assertIn("Done.", md)

            offline_rt = self._make_runtime(root, _FakeModelManager(fail=True))
            enhanced = asyncio.run(offline_rt.enhance_prompt("fix bug in parser", "Python workspace"))
            self.assertIn("Goal:\nfix bug in parser", enhanced)
            self.assertIn("Workspace context:\nPython workspace", enhanced)


class KiloRulesAndOllamaRuntimeTests(unittest.TestCase):
    def test_rule_file_roundtrip_and_discover(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            rule_path = root / ".kilocode" / "rules" / "style.md"
            save_rule_file(rule_path, "# Style Guide\nUse dataclasses.\n")
            self.assertEqual(read_rule_file(rule_path), "# Style Guide\nUse dataclasses.\n")
            with patch("pathlib.Path.home", return_value=root / "home"):
                rules = discover_rules(root)
            self.assertEqual(len(rules), 1)
            self.assertEqual(rules[0]["name"], "style.md")
            self.assertEqual(rules[0]["scope"], "project")

    def test_ollama_runtime_set_base_url_normalizes_v1(self) -> None:
        mgr = OllamaRuntimeManager()
        normalized = mgr.set_base_url("http://127.0.0.1:11435/v1/")
        self.assertEqual(normalized, "http://127.0.0.1:11435")
        self.assertEqual(mgr.base_url, "http://127.0.0.1:11435")


class ThemeUpgradeContractTests(unittest.TestCase):
    def test_dark_contract_and_refined_card_qss(self) -> None:
        from aura.ui.theme.tokens import FONT_STACK, theme_contract

        self.assertEqual(DARK["bg"], "#090B10")
        self.assertEqual(DARK["accent"], "#3478F6")
        self.assertNotEqual(LIGHT["bg"], DARK["bg"])
        self.assertIn("Plus Jakarta Sans", FONT_STACK)
        self.assertIn("Plus Jakarta Sans", theme_contract()["fonts"]["ui"])

        for theme_name in ("dark", "light", "cyber"):
            qss = build_qss(theme_name)
            self.assertIn("QFrame#thoughtCard", qss)
            self.assertIn(f"border-radius: {RADIUS['sm']}px;", qss)
            self.assertIn("qlineargradient", qss)
            self.assertNotIn("border-left: 3px solid", qss)


if __name__ == "__main__":
    unittest.main()
