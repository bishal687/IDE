"""Unit tests for the agent runtime: persistence, mode gating, approvals.

The model manager is replaced with a scripted fake so the loop can be driven
without a network call.
"""
from __future__ import annotations

import asyncio
import json
import threading
from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import pytest

from aura.agent.runtime import AgentExecutionError, AgentRuntime
from aura.core.workspace import WorkspaceManager
from aura.storage.db import Storage
from aura.tools.agent_tools import AgentTools


# --------------------------------------------------------------------------
# Fake model manager
# --------------------------------------------------------------------------
@dataclass
class _Chunk:
    delta: str = ""
    done: bool = False
    tool_calls: list[dict[str, Any]] = field(default_factory=list)
    error: str = ""


class FakeModelManager:
    """Replays a fixed list of turns; each turn is (text, [tool_calls])."""

    def __init__(self, turns: list[tuple[str, list[dict[str, Any]]]]) -> None:
        self.turns = turns
        self._i = 0

    async def chat(self, messages, tools=None, stream=True, role: str = "", **_kwargs) -> AsyncIterator[_Chunk]:
        text, calls = self.turns[min(self._i, len(self.turns) - 1)]
        self._i += 1
        if text:
            yield _Chunk(delta=text)
        yield _Chunk(done=True, tool_calls=calls)


def _tc(name: str, **args: Any) -> dict[str, Any]:
    return {"id": f"call_{name}", "function": {"name": name, "arguments": json.dumps(args)}}


def _runtime(tmp_path: Path, turns, *, with_storage: bool = True) -> AgentRuntime:
    ws = WorkspaceManager()
    ws.open(tmp_path)
    tools = AgentTools(ws)
    mm = FakeModelManager(turns)
    storage = Storage(tmp_path / "state.db") if with_storage else None
    return AgentRuntime(mm, tools, storage=storage)


# --------------------------------------------------------------------------
# Tests
# --------------------------------------------------------------------------
def test_create_session_persists(tmp_path: Path) -> None:
    rt = _runtime(tmp_path, [("hello", [])])
    session = rt.create_session()
    rec = rt.storage.load_session(session.id)
    assert rec is not None
    assert rec.workspace_root == str(tmp_path)
    assert rec.messages[0]["role"] == "system"


def test_run_persists_conversation(tmp_path: Path) -> None:
    rt = _runtime(tmp_path, [("hi there", [])])
    sid = rt.create_session().id
    out = asyncio.run(rt.run(sid, "hello"))
    assert "hi there" in out

    rec = rt.storage.load_session(sid)
    roles = [m["role"] for m in rec.messages]
    assert roles[0] == "system"
    assert "user" in roles
    assert "assistant" in roles


def test_run_executes_safe_tool_without_approval(tmp_path: Path) -> None:
    (tmp_path / "a.txt").write_text("content\n", encoding="utf-8")
    turns = [("", [_tc("read_file", path="a.txt")]), ("done reading", [])]
    rt = _runtime(tmp_path, turns)
    sid = rt.create_session().id

    seen: list[tuple[str, str]] = []
    asyncio.run(rt.run(sid, "read it", on_tool_result=lambda n, r: seen.append((n, r))))

    assert seen and seen[0][0] == "read_file"
    assert "content" in seen[0][1]


def test_parallel_read_tools_run_concurrently_and_keep_result_order(tmp_path: Path) -> None:
    calls = [
        _tc("read_file", path="first.py"),
        _tc("read_file", path="second.py"),
    ]
    calls[0]["id"] = "read_first"
    calls[1]["id"] = "read_second"
    rt = _runtime(tmp_path, [("", calls), ("done", [])])
    sid = rt.create_session().id
    rendezvous = threading.Barrier(2)

    def synchronized_read(path: str) -> dict[str, str]:
        rendezvous.wait(timeout=2)
        return {"path": path}

    rt.tools.read_file = synchronized_read
    asyncio.run(rt.run(sid, "inspect both files"))

    tool_results = [
        json.loads(message.content)
        for message in rt.sessions[sid].messages
        if message.role == "tool"
    ]
    assert tool_results == [{"path": "first.py"}, {"path": "second.py"}]


def test_mixed_write_and_read_calls_preserve_sequential_order(tmp_path: Path) -> None:
    calls = [
        _tc("write_file", path="ordered.txt", content="new"),
        _tc("read_file", path="ordered.txt"),
    ]
    calls[0]["id"] = "write_first"
    calls[1]["id"] = "read_after"
    rt = _runtime(tmp_path, [("", calls), ("done", [])])
    rt.set_permission_mode("trusted")
    sid = rt.create_session().id

    asyncio.run(rt.run(sid, "write then read"))

    tool_results = [
        json.loads(message.content)
        for message in rt.sessions[sid].messages
        if message.role == "tool"
    ]
    assert tool_results[1]["content"] == "new"


def test_mode_gating_blocks_write_in_plan_mode(tmp_path: Path) -> None:
    turns = [("", [_tc("write_file", path="x.txt", content="nope")]), ("ok", [])]
    rt = _runtime(tmp_path, turns)
    sid = rt.create_session(mode="plan").id

    results: list[tuple[str, str]] = []
    asyncio.run(rt.run(sid, "write it", on_tool_result=lambda n, r: results.append((n, r))))

    assert not (tmp_path / "x.txt").exists(), "plan mode must not write files"
    assert any("not allowed" in r for _, r in results)


def test_approval_rejected_blocks_write(tmp_path: Path) -> None:
    turns = [("", [_tc("write_file", path="y.txt", content="data")]), ("ok", [])]
    rt = _runtime(tmp_path, turns)
    sid = rt.create_session().id

    def on_approval(aid, name, args, old_text, new_text):
        # Reject asynchronously, after the future is registered.
        loop = asyncio.get_running_loop()
        loop.call_soon(rt.resolve_approval, aid, False)

    asyncio.run(rt.run(sid, "write", on_approval=on_approval))
    assert not (tmp_path / "y.txt").exists()


def test_approval_accepted_allows_write(tmp_path: Path) -> None:
    turns = [("", [_tc("write_file", path="z.txt", content="data")]), ("ok", [])]
    rt = _runtime(tmp_path, turns)
    sid = rt.create_session().id

    def on_approval(aid, name, args, old_text, new_text):
        loop = asyncio.get_running_loop()
        loop.call_soon(rt.resolve_approval, aid, True)

    asyncio.run(rt.run(sid, "write", on_approval=on_approval))
    assert (tmp_path / "z.txt").read_text(encoding="utf-8") == "data"


def test_trusted_mode_writes_without_approval_and_tracks_change(tmp_path: Path) -> None:
    turns = [("", [_tc("write_file", path="new.txt", content="data")]), ("ok", [])]
    rt = _runtime(tmp_path, turns)
    rt.set_permission_mode("trusted")
    sid = rt.create_session().id
    approvals: list[str] = []

    def on_approval(aid, name, args, old_text, new_text):
        approvals.append(name)

    asyncio.run(rt.run(sid, "write", on_approval=on_approval))
    assert approvals == []
    assert (tmp_path / "new.txt").read_text(encoding="utf-8") == "data"
    changes = rt.run_changes(sid)
    assert changes["new.txt"]["status"] == "created"

    restored, errors = rt.restore_files(sid)
    assert restored == 1 and errors == []
    assert not (tmp_path / "new.txt").exists()


def test_trusted_mode_still_asks_for_delete(tmp_path: Path) -> None:
    (tmp_path / "keep.txt").write_text("x", encoding="utf-8")
    turns = [("", [_tc("delete_file", path="keep.txt")]), ("ok", [])]
    rt = _runtime(tmp_path, turns)
    rt.set_permission_mode("trusted")
    sid = rt.create_session().id
    asked: list[str] = []

    def on_approval(aid, name, args, old_text, new_text):
        asked.append(name)
        loop = asyncio.get_running_loop()
        loop.call_soon(rt.resolve_approval, aid, False)

    asyncio.run(rt.run(sid, "delete", on_approval=on_approval))
    assert asked == ["delete_file"]
    assert (tmp_path / "keep.txt").exists()


def test_modified_file_restores_previous_content(tmp_path: Path) -> None:
    (tmp_path / "f.txt").write_text("old\n", encoding="utf-8")
    turns = [("", [_tc("write_file", path="f.txt", content="new\n")]), ("ok", [])]
    rt = _runtime(tmp_path, turns)
    rt.set_permission_mode("trusted")
    sid = rt.create_session().id
    asyncio.run(rt.run(sid, "write"))
    assert (tmp_path / "f.txt").read_text(encoding="utf-8") == "new\n"
    rt.restore_files(sid)
    assert (tmp_path / "f.txt").read_text(encoding="utf-8") == "old\n"


def test_approval_receives_diff_preview(tmp_path: Path) -> None:
    (tmp_path / "d.txt").write_text("old line\n", encoding="utf-8")
    turns = [("", [_tc("write_file", path="d.txt", content="new line\n")]), ("ok", [])]
    rt = _runtime(tmp_path, turns)
    sid = rt.create_session().id

    captured: dict[str, str] = {}

    def on_approval(aid, name, args, old_text, new_text):
        captured["old"] = old_text
        captured["new"] = new_text
        asyncio.get_running_loop().call_soon(rt.resolve_approval, aid, False)

    asyncio.run(rt.run(sid, "write", on_approval=on_approval))
    assert captured["old"] == "old line\n"
    assert captured["new"] == "new line\n"


def test_set_mode_swaps_system_prompt(tmp_path: Path) -> None:
    rt = _runtime(tmp_path, [("x", [])])
    sid = rt.create_session(mode="code").id
    before = rt.sessions[sid].messages[0].content

    rt.set_mode(sid, "ask")
    after = rt.sessions[sid].messages[0].content
    assert rt.sessions[sid].mode.name == "ask"
    assert before != after
    assert rt.storage.load_session(sid).mode == "ask"


def test_cancel_stops_run(tmp_path: Path) -> None:
    turns = [("", [_tc("read_file", path="a.txt")]), ("more", [])]
    rt = _runtime(tmp_path, turns)
    sid = rt.create_session().id
    (tmp_path / "a.txt").write_text("x", encoding="utf-8")

    def on_tool(name, args):
        rt.cancel(sid)

    out = asyncio.run(rt.run(sid, "go", on_tool=on_tool))
    assert "cancelled" in out


def test_unknown_session_raises(tmp_path: Path) -> None:
    rt = _runtime(tmp_path, [("x", [])])
    with pytest.raises(ValueError):
        asyncio.run(rt.run("nope", "hi"))


def test_runtime_works_without_storage(tmp_path: Path) -> None:
    rt = _runtime(tmp_path, [("fine", [])], with_storage=False)
    sid = rt.create_session().id
    assert "fine" in asyncio.run(rt.run(sid, "hello"))


def test_model_connection_failure_raises_instead_of_completing(tmp_path: Path) -> None:
    class BrokenModelManager:
        async def chat(self, *_args, **_kwargs):
            raise ConnectionError("All connection attempts failed")
            yield

    rt = _runtime(tmp_path, [("unused", [])])
    rt.model_manager = BrokenModelManager()
    sid = rt.create_session().id
    statuses: list[str] = []

    with pytest.raises(AgentExecutionError, match="All connection attempts failed"):
        asyncio.run(rt.run(sid, "build a feature", on_status=statuses.append))

    assert statuses[-1].startswith("Error:")


def test_large_tool_result_is_truncated_but_stays_valid_json(tmp_path: Path) -> None:
    rt = _runtime(tmp_path, [("unused", [])])
    rt.tools.read_file = lambda path: {"path": path, "content": "x" * 50000}

    payload = rt._tool_dispatch("read_file", {"path": "big.txt"})
    data = json.loads(payload)

    assert data["truncated"] is True
    assert len(data["content"]) < 50000
    assert len(payload) <= 14100


def test_audit_args_are_redacted(tmp_path: Path) -> None:
    secret = "AKIAIOSFODNN7EXAMPLE"
    turns = [("", [_tc("write_file", path="secret.txt", content=secret)]), ("ok", [])]
    rt = _runtime(tmp_path, turns)
    rt.set_permission_mode("trusted")
    sid = rt.create_session().id

    asyncio.run(rt.run(sid, "write the secret"))

    with rt.storage._connect() as conn:
        rows = conn.execute("SELECT args_json FROM audit_log").fetchall()

    assert rows
    for (args_json,) in rows:
        assert secret not in args_json
        assert "[REDACTED]" in args_json


def test_denied_command_is_never_executed(tmp_path: Path) -> None:
    marker = tmp_path / "should-not-exist.txt"
    marker.write_text("keep", encoding="utf-8")
    turns = [("", [_tc("run_command", command=f"rm -rf {marker}")]), ("ok", [])]
    rt = _runtime(tmp_path, turns)
    rt.set_permission_mode("trusted")
    sid = rt.create_session().id

    results: list[tuple[str, str]] = []
    asyncio.run(rt.run(sid, "delete it", on_tool_result=lambda n, r: results.append((n, r))))

    assert marker.exists()
    assert results and "blocked by policy" in results[0][1]
