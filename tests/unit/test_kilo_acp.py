"""Kilo ACP client tests using an in-memory JSON-RPC server."""
from __future__ import annotations

import io
import json
import queue
import threading
from typing import Any

import pytest

from aura.integrations import kilo_acp
from aura.integrations.acp_transport import ACPRequestTimeout
from aura.integrations.kilo_acp import (
    ACPUnsupportedOperation,
    AgentMessageDelta,
    AgentMessageStart,
    KiloACPAuthenticationRequired,
    KiloACPClient,
    KiloACPError,
    PermissionRequest,
    PlanUpdate,
    TaskCancelled,
    ToolCallComplete,
    ToolCallStart,
    ToolFailure,
)


class _QueuedReader:
    def __init__(self) -> None:
        self.lines: queue.Queue[str | None] = queue.Queue()

    def readline(self) -> str:
        line = self.lines.get()
        return "" if line is None else line

    def put(self, line: str | None) -> None:
        self.lines.put(line)


class _FakeStdin:
    def __init__(self, process: _FakeProcess) -> None:
        self.process = process
        self.messages: list[dict[str, Any]] = []
        self.closed = False

    def write(self, payload: str) -> int:
        message = json.loads(payload)
        self.messages.append(message)
        self.process.handle(message)
        return len(payload)

    def flush(self) -> None:
        return

    def close(self) -> None:
        self.closed = True
        self.process.stdout.put(None)


class _FakeProcess:
    def __init__(
        self,
        *,
        capabilities: dict[str, Any] | None = None,
        protocol_version: int = 1,
        prompt_stop_reason: str = "end_turn",
        permission: bool = False,
        hold_prompt: bool = False,
    ) -> None:
        self.stdout = _QueuedReader()
        self.stderr = io.StringIO()
        self.stdin = _FakeStdin(self)
        self.returncode: int | None = None
        self.pid = 8001
        self.capabilities = capabilities if capabilities is not None else {
            "loadSession": True,
            "sessionCapabilities": {
                "list": {},
                "close": {},
                "fork": {},
                "setMode": {},
            },
        }
        self.protocol_version = protocol_version
        self.prompt_stop_reason = prompt_stop_reason
        self.permission = permission
        self.hold_prompt = hold_prompt
        self.prompt_request: dict[str, Any] | None = None
        self.permission_result: dict[str, Any] | None = None
        self.list_responses: list[dict[str, Any]] | None = None
        self.prompt_error: dict[str, Any] | None = None
        self.auth_methods = [
            {"id": "terminal-login", "name": "Login", "type": "terminal"}
        ]

    def handle(self, message: dict[str, Any]) -> None:
        method = message.get("method")
        request_id = message.get("id")
        params = message.get("params", {})
        if method == "initialize":
            result = {
                "protocolVersion": self.protocol_version,
                "agentInfo": {"name": "Kilo", "version": "7.8.12"},
                "agentCapabilities": self.capabilities,
                "authMethods": self.auth_methods,
            }
            self.respond(request_id, result)
        elif method in {"session/new", "session/load", "session/fork"}:
            session_id = params.get("sessionId", "ses_test")
            result = {
                "sessionId": session_id,
                "configOptions": [
                    {
                        "id": "model",
                        "currentValue": "kilo/default",
                        "options": [
                            {"value": "kilo/default", "name": "Default"},
                            {"value": "kilo/free", "name": "Free"},
                        ],
                    },
                    {
                        "id": "mode",
                        "currentValue": "code",
                        "options": [
                            {"value": "code", "name": "Code"},
                            {"value": "plan", "name": "Plan"},
                        ],
                    },
                ],
            }
            if method == "session/load":
                self.update(session_id, "agent_message_chunk", content={"type": "text", "text": "old"})
            self.respond(request_id, result)
        elif method == "session/set_config_option":
            self.respond(
                request_id,
                {
                    "configOptions": [
                        {
                            "id": "model",
                            "currentValue": params.get("value", "kilo/default"),
                            "options": [
                                {"value": "kilo/default"},
                                {"value": "kilo/free"},
                            ],
                        },
                        {
                            "id": "mode",
                            "currentValue": params.get("value", "code"),
                            "options": [
                                {"value": "code"},
                                {"value": "plan"},
                            ],
                        },
                    ]
                },
            )
        elif method == "session/list":
            result = (
                self.list_responses.pop(0)
                if self.list_responses
                else {"sessions": [{"sessionId": "ses_test"}]}
            )
            self.respond(request_id, result)
        elif method in {"session/close", "session/set_mode"}:
            self.respond(request_id, {})
        elif method == "session/prompt":
            if self.prompt_error is not None:
                self.respond(request_id, error=self.prompt_error)
                return
            if self.hold_prompt:
                self.prompt_request = message
                return
            if self.permission:
                self.stdout.put(
                    json.dumps(
                        {
                            "jsonrpc": "2.0",
                            "id": "perm-1",
                            "method": "session/request_permission",
                            "params": {
                                "sessionId": params.get("sessionId"),
                                "toolCall": {
                                    "toolCallId": "call-1",
                                    "title": "Run tests",
                                    "rawInput": {"command": "pytest"},
                                },
                                "options": [
                                    {
                                        "optionId": "allow-once",
                                        "name": "Allow once",
                                        "kind": "allow_once",
                                    },
                                    {
                                        "optionId": "reject-once",
                                        "name": "Reject",
                                        "kind": "reject_once",
                                    },
                                ],
                            },
                        }
                    )
                    + "\n"
                )
            self.update(
                params.get("sessionId", ""),
                "agent_message_chunk",
                content={"type": "text", "text": "structured reply"},
            )
            self.respond(request_id, {"stopReason": self.prompt_stop_reason})
        elif method == "session/cancel":
            if self.prompt_request is not None:
                self.respond(self.prompt_request["id"], {"stopReason": "cancelled"})
                self.prompt_request = None
        elif method == "auth/status":
            self.respond(request_id, {"authenticated": True, "status": "authenticated"})
        elif method == "authenticate":
            self.respond(request_id, {})
        elif method == "$/cancelRequest":
            return

    def update(self, session_id: str, kind: str, **fields: Any) -> None:
        payload = {
            "jsonrpc": "2.0",
            "method": "session/update",
            "params": {
                "sessionId": session_id,
                "update": {"sessionUpdate": kind, **fields},
            },
        }
        self.stdout.put(json.dumps(payload) + "\n")

    def respond(self, request_id, result=None, error=None) -> None:
        message = {"jsonrpc": "2.0", "id": request_id}
        message["error" if error is not None else "result"] = (
            error if error is not None else result
        )
        self.stdout.put(json.dumps(message) + "\n")

    def poll(self) -> int | None:
        return self.returncode

    def wait(self, timeout: float | None = None) -> int:
        self.returncode = 0
        return 0

    def kill(self) -> None:
        self.returncode = -9
        self.stdout.put(None)


def _client(monkeypatch, process: _FakeProcess, **kwargs) -> KiloACPClient:
    monkeypatch.setattr(kilo_acp, "launch_acp_process", lambda *_args, **_kw: process)
    client = KiloACPClient(**kwargs)
    client.connect(".")
    client.initialize()
    return client


def test_initialize_discovers_capabilities_and_auth_without_claiming_login(monkeypatch) -> None:
    process = _FakeProcess()
    client = _client(monkeypatch, process)
    try:
        capabilities = client.get_capabilities()
        assert capabilities.protocol_version == 1
        assert capabilities.runtime_version == "7.8.12"
        assert capabilities.load_session is True
        assert capabilities.list_sessions is True
        assert capabilities.close_session is True
        assert capabilities.fork_session is True
        assert capabilities.auth_methods[0].method_id == "terminal-login"
        assert client.get_health().auth_status == "unknown"
        assert not any(m["method"] == "auth/status" for m in process.stdin.messages)
    finally:
        client.shutdown()


def test_initialization_rejects_unsupported_protocol(monkeypatch) -> None:
    process = _FakeProcess(protocol_version=2)
    monkeypatch.setattr(kilo_acp, "launch_acp_process", lambda *_a, **_k: process)
    client = KiloACPClient()
    client.connect(".")

    with pytest.raises(KiloACPError, match="requires ACP v1"):
        client.initialize()
    assert process.stdin.closed is True


def test_initialize_timeout_closes_started_process(monkeypatch) -> None:
    process = _FakeProcess()
    process.handle = lambda _message: None
    monkeypatch.setattr(kilo_acp, "launch_acp_process", lambda *_a, **_kw: process)
    client = KiloACPClient(startup_timeout=0.01)
    client.connect(".")

    with pytest.raises(ACPRequestTimeout):
        client.initialize()

    assert process.stdin.closed is True
    assert client.connected is False


def test_sessions_models_modes_and_capability_gates(monkeypatch) -> None:
    process = _FakeProcess()
    client = _client(monkeypatch, process)
    try:
        created = client.create_session(".")
        assert created["sessionId"] == "ses_test"
        client.set_model("ses_test", "kilo/free")
        client.set_mode("ses_test", "plan")
        assert any(
            item.get("method") == "session/set_config_option"
            and item["params"]["value"] == "kilo/free"
            for item in process.stdin.messages
        )
        assert any(
            item.get("method") == "session/set_config_option"
            and item["params"]["value"] == "plan"
            for item in process.stdin.messages
        )
        assert client.list_sessions(".") == [{"sessionId": "ses_test"}]
        forked = client.fork_session("ses_test", ".")
        assert forked["sessionId"] == "ses_test"
        client.close_session("ses_test")
        assert "session/close" in [item.get("method") for item in process.stdin.messages]
    finally:
        client.shutdown()


def test_list_sessions_follows_pagination_cursor(monkeypatch) -> None:
    process = _FakeProcess()
    client = _client(monkeypatch, process)
    process.list_responses = [
        {"sessions": [{"sessionId": "ses_one"}], "nextCursor": "page-2"},
        {"sessions": [{"sessionId": "ses_two"}]},
    ]
    try:
        assert client.list_sessions(".") == [
            {"sessionId": "ses_one"},
            {"sessionId": "ses_two"},
        ]
        requests = [
            item for item in process.stdin.messages
            if item.get("method") == "session/list"
        ]
        assert len(requests) == 2
        assert requests[1]["params"]["cursor"] == "page-2"
    finally:
        client.shutdown()


def test_unsupported_session_methods_are_not_sent(monkeypatch) -> None:
    process = _FakeProcess(capabilities={})
    client = _client(monkeypatch, process)
    try:
        with pytest.raises(ACPUnsupportedOperation, match="session/load"):
            client.load_session("prior", ".")
        with pytest.raises(ACPUnsupportedOperation, match="session/list"):
            client.list_sessions(".")
        methods = [item.get("method") for item in process.stdin.messages]
        assert "session/load" not in methods
        assert "session/list" not in methods
    finally:
        client.shutdown()


def test_loading_session_maps_replayed_updates(monkeypatch) -> None:
    process = _FakeProcess()
    events = []
    client = _client(monkeypatch, process, on_event=events.append)
    try:
        client.load_session("ses_old", ".", replay_events=True)
        replayed = [event for event in events if isinstance(event, AgentMessageDelta)]
        assert len(replayed) == 1
        assert replayed[0].text == "old"
        assert replayed[0].replayed is True
    finally:
        client.shutdown()


def test_prompt_streams_typed_events_and_reports_completion(monkeypatch) -> None:
    process = _FakeProcess()
    events = []
    client = _client(monkeypatch, process, on_event=events.append)
    try:
        client.create_session(".")
        result = client.send_prompt("ses_test", "hello")
        assert result.exit_code == 0
        assert result.stop_reason == "end_turn"
        assert result.first_event_seconds is not None
        assert any(
            isinstance(event, AgentMessageDelta) and event.text == "structured reply"
            for event in events
        )
    finally:
        client.shutdown()


def test_permission_request_preserves_options_and_selected_response(monkeypatch) -> None:
    process = _FakeProcess(permission=True)
    events = []
    permissions: list[PermissionRequest] = []
    client = _client(
        monkeypatch,
        process,
        on_event=events.append,
        on_permission=lambda request: permissions.append(request),
    )
    try:
        client.create_session(".")
        result = client.send_prompt("ses_test", "run the test suite")
        assert result.exit_code == 0
        assert permissions[0].title == "Run tests"
        assert [option.option_id for option in permissions[0].options] == [
            "allow-once",
            "reject-once",
        ]
        client.resolve_permission("perm-1", "allow-once")
        assert process.permission_result is None
        response = next(
            item for item in process.stdin.messages if item.get("id") == "perm-1"
        )
        assert response["result"] == {
            "outcome": {"outcome": "selected", "optionId": "allow-once"}
        }
    finally:
        client.shutdown()


def test_permission_without_ui_callback_is_cancelled_not_approved(monkeypatch) -> None:
    process = _FakeProcess(permission=True)
    client = _client(monkeypatch, process)
    try:
        client.create_session(".")
        client.send_prompt("ses_test", "run the test suite")
        response = next(
            item for item in process.stdin.messages if item.get("id") == "perm-1"
        )
        assert response["result"] == {"outcome": {"outcome": "cancelled"}}
    finally:
        client.shutdown()


def test_cancel_prompt_uses_acp_cancel_and_returns_cancelled_result(monkeypatch) -> None:
    process = _FakeProcess(hold_prompt=True)
    events = []
    client = _client(
        monkeypatch, process, cancel_grace_period=1, on_event=events.append
    )
    client.create_session(".")
    result: list[Any] = []
    worker = threading.Thread(
        target=lambda: result.append(client.send_prompt("ses_test", "long task"))
    )
    try:
        worker.start()
        deadline = threading.Event()
        for _ in range(100):
            if process.prompt_request is not None:
                break
            deadline.wait(0.005)
        client.cancel_prompt()
        worker.join(timeout=2)
        assert not worker.is_alive()
        assert result[0].stop_reason == "cancelled"
        assert client.timings["cancel_latency"] >= 0
        assert any(isinstance(event, TaskCancelled) for event in events)
        assert any(item.get("method") == "session/cancel" for item in process.stdin.messages)
    finally:
        client.shutdown()


def test_cancel_before_prompt_request_assignment_is_honored(monkeypatch) -> None:
    process = _FakeProcess(hold_prompt=True)
    client = _client(monkeypatch, process, cancel_grace_period=1)
    client.create_session(".")
    client.on_event = lambda event: (
        client.cancel_prompt() if isinstance(event, AgentMessageStart) else None
    )
    try:
        result = client.send_prompt("ses_test", "cancel immediately")
        assert result.stop_reason == "cancelled"
        assert any(
            item.get("method") == "session/cancel"
            for item in process.stdin.messages
        )
    finally:
        client.shutdown()


def test_authentication_required_prompt_error_updates_health(monkeypatch) -> None:
    process = _FakeProcess()
    client = _client(monkeypatch, process)
    client.create_session(".")
    process.prompt_error = {
        "code": 401,
        "message": "authentication required",
    }
    try:
        with pytest.raises(KiloACPAuthenticationRequired, match="kilo auth login"):
            client.send_prompt("ses_test", "hello")
        assert client.get_health().auth_status == "unauthenticated"
    finally:
        client.shutdown()


def test_auth_status_is_only_queried_when_advertised(monkeypatch) -> None:
    process = _FakeProcess()
    process.capabilities["authStatus"] = True
    client = _client(monkeypatch, process)
    try:
        result = client.get_auth_status()
        assert result == {"authenticated": True, "status": "authenticated"}
        assert client.get_health().auth_status == "authenticated"
        assert "auth/status" in [item.get("method") for item in process.stdin.messages]
    finally:
        client.shutdown()


def test_agent_handled_auth_method_updates_auth_state(monkeypatch) -> None:
    process = _FakeProcess()
    process.auth_methods = [{"id": "browser-login", "name": "Login", "type": "agent"}]
    client = _client(monkeypatch, process)
    try:
        client.authenticate("browser-login")
        assert client.get_health().auth_status == "authenticated"
        assert "authenticate" in [item.get("method") for item in process.stdin.messages]
        client.shutdown()
        assert client.get_health().auth_status == "unknown"
    finally:
        client.shutdown()


def test_prompt_timeout_terminates_unresponsive_acp_process(monkeypatch) -> None:
    process = _FakeProcess(hold_prompt=True)
    client = _client(monkeypatch, process, prompt_timeout=0.01)
    client.create_session(".")

    with pytest.raises(ACPRequestTimeout, match="timed out"):
        client.send_prompt("ses_test", "stuck")

    assert process.stdin.closed is True
    assert client.connected is False


def test_authentication_is_only_attempted_for_advertised_agent_methods(monkeypatch) -> None:
    process = _FakeProcess()
    client = _client(monkeypatch, process)
    try:
        with pytest.raises(ACPUnsupportedOperation, match="interactive terminal"):
            client.authenticate("terminal-login")
        assert "authenticate" not in [item.get("method") for item in process.stdin.messages]
    finally:
        client.shutdown()


def test_unknown_auth_method_type_is_not_called(monkeypatch) -> None:
    process = _FakeProcess()
    process.auth_methods = [{"id": "custom-login", "name": "Login"}]
    client = _client(monkeypatch, process)
    try:
        with pytest.raises(ACPUnsupportedOperation, match="did not identify"):
            client.authenticate("custom-login")
        assert "authenticate" not in [item.get("method") for item in process.stdin.messages]
    finally:
        client.shutdown()


def test_plan_and_tool_updates_map_to_structured_events() -> None:
    client = KiloACPClient()
    try:
        events = client._map_update(
            "s1",
            {"sessionUpdate": "plan", "entries": [{"content": "tests", "status": "pending"}]},
            False,
        )
        assert isinstance(events[0], PlanUpdate)
        assert events[0].steps[0]["content"] == "tests"
        started = client._map_update(
            "s1",
            {
                "sessionUpdate": "tool_call",
                "toolCallId": "c1",
                "title": "Run",
                "rawInput": {"cmd": "pytest"},
                "status": "in_progress",
            },
            False,
        )
        assert isinstance(started[0], ToolCallStart)
        completed = client._map_update(
            "s1",
            {
                "sessionUpdate": "tool_call_update",
                "toolCallId": "c1",
                "title": "Run",
                "rawOutput": {"exitCode": 0},
                "status": "completed",
            },
            False,
        )
        assert isinstance(completed[0], ToolCallComplete)
        failed = client._map_update(
            "s1",
            {
                "sessionUpdate": "tool_call_update",
                "toolCallId": "c2",
                "title": "Build",
                "error": {"message": "failed"},
                "status": "failed",
            },
            False,
        )
        assert isinstance(failed[0], ToolFailure)
        assert failed[0].message == "failed"
    finally:
        client.shutdown()
