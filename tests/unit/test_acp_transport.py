"""Mock subprocess tests for ACP JSON-RPC transport behavior."""
from __future__ import annotations

import io
import json
import queue
import threading
import time
from typing import Any

import pytest

from aura.integrations.acp_transport import (
    ACPProtocolError,
    ACPRemoteError,
    ACPRequestCancelled,
    ACPRequestTimeout,
    ACPTransport,
    ACPTransportClosed,
)


class _QueuedReader:
    def __init__(self) -> None:
        self._lines: queue.Queue[str | None] = queue.Queue()

    def readline(self) -> str:
        line = self._lines.get()
        return "" if line is None else line

    def put(self, line: str | None) -> None:
        self._lines.put(line)


class _FakeStdin:
    def __init__(self, process: _FakeProcess) -> None:
        self.process = process
        self.closed = False
        self.messages: list[dict[str, Any]] = []

    def write(self, payload: str) -> int:
        message = json.loads(payload)
        self.messages.append(message)
        if self.process.handler is not None:
            self.process.handler(message)
        return len(payload)

    def flush(self) -> None:
        return

    def close(self) -> None:
        self.closed = True
        self.process.stdout.put(None)


class _FakeProcess:
    def __init__(self, handler=None) -> None:
        self.stdout = _QueuedReader()
        self.stderr = io.StringIO()
        self.returncode: int | None = None
        self.pid = 7301
        self.handler = handler
        self.stdin = _FakeStdin(self)
        self.terminated = False

    def poll(self) -> int | None:
        return self.returncode

    def wait(self, timeout: float | None = None) -> int:
        self.returncode = 0
        return 0

    def kill(self) -> None:
        self.terminated = True
        self.returncode = -9
        self.stdout.put(None)

    def respond(self, request_id, result=None, error=None) -> None:
        message: dict[str, Any] = {"jsonrpc": "2.0", "id": request_id}
        message["error" if error is not None else "result"] = (
            error if error is not None else result
        )
        self.stdout.put(json.dumps(message) + "\n")


def _wait_for(predicate, timeout: float = 1.0) -> None:
    deadline = time.monotonic() + timeout
    while not predicate():
        if time.monotonic() >= deadline:
            raise AssertionError("condition was not met before timeout")
        time.sleep(0.005)


def test_request_response_matching_and_notification_delivery() -> None:
    process = _FakeProcess()
    notifications: list[dict] = []
    transport = ACPTransport(process, on_notification=notifications.append)
    try:
        handle = transport.request_async("initialize", {})
        request = process.stdin.messages[0]
        process.stdout.put(
            json.dumps(
                {
                    "jsonrpc": "2.0",
                    "method": "session/update",
                    "params": {"sessionId": "s1", "update": {"sessionUpdate": "plan"}},
                }
            )
            + "\n"
        )
        process.respond(request["id"], {"protocolVersion": 1})

        assert handle.result(timeout=1) == {"protocolVersion": 1}
        _wait_for(lambda: len(notifications) == 1)
        assert notifications[0]["method"] == "session/update"
    finally:
        transport.close()


def test_concurrent_requests_match_out_of_order_responses() -> None:
    barrier = threading.Condition()
    received: list[dict] = []
    process = _FakeProcess()

    def handler(message):
        if "id" not in message:
            return
        with barrier:
            received.append(message)
            if len(received) == 2:
                second, first = received[1], received[0]
                process.respond(second["id"], {"method": second["method"]})
                process.respond(first["id"], {"method": first["method"]})
                barrier.notify_all()

    process.handler = handler
    transport = ACPTransport(process)
    results: dict[str, Any] = {}

    def invoke(method: str) -> None:
        results[method] = transport.request(method, {}, timeout=1)

    threads = [threading.Thread(target=invoke, args=(method,)) for method in ("one", "two")]
    try:
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(timeout=2)
        assert results == {"one": {"method": "one"}, "two": {"method": "two"}}
    finally:
        transport.close()


def test_server_request_is_delivered_and_can_be_answered() -> None:
    process = _FakeProcess()
    received: list[dict] = []
    transport: ACPTransport

    def handle(message):
        received.append(message)
        transport.respond(message["id"], result={"outcome": {"outcome": "cancelled"}})

    transport = ACPTransport(process, on_server_request=handle)
    try:
        process.stdout.put(
            json.dumps(
                {
                    "jsonrpc": "2.0",
                    "id": "permission-1",
                    "method": "session/request_permission",
                    "params": {"sessionId": "s1", "options": []},
                }
            )
            + "\n"
        )
        _wait_for(lambda: len(received) == 1)
        assert process.stdin.messages == [
            {
                "jsonrpc": "2.0",
                "id": "permission-1",
                "result": {"outcome": {"outcome": "cancelled"}},
            }
        ]
    finally:
        transport.close()


def test_remote_error_is_structured() -> None:
    process = _FakeProcess(lambda message: process.respond(
        message["id"], error={"code": -32000, "message": "agent error", "data": {"retry": False}}
    ))
    transport = ACPTransport(process)
    try:
        with pytest.raises(ACPRemoteError) as error:
            transport.request("session/new", {}, timeout=1)
        assert error.value.code == -32000
        assert error.value.message == "agent error"
        assert error.value.data == {"retry": False}
    finally:
        transport.close()


def test_malformed_json_fails_pending_request() -> None:
    process = _FakeProcess()
    transport = ACPTransport(process)
    handle = transport.request_async("initialize", {})
    process.stdout.put("not-json\n")

    with pytest.raises(ACPProtocolError, match="invalid JSON"):
        handle.result(timeout=1)
    assert transport.is_open is False
    transport.close()


def test_process_eof_fails_pending_request() -> None:
    process = _FakeProcess()
    transport = ACPTransport(process)
    handle = transport.request_async("initialize", {})
    process.returncode = 17
    process.stdout.put(None)

    with pytest.raises(ACPTransportClosed, match="ended unexpectedly"):
        handle.result(timeout=1)
    transport.close()


def test_request_timeout_cancels_pending_id() -> None:
    process = _FakeProcess()
    transport = ACPTransport(process)
    try:
        with pytest.raises(ACPRequestTimeout):
            transport.request("initialize", {}, timeout=0.01)
        assert transport._pending == {}
    finally:
        transport.close()


def test_pending_request_can_be_cancelled() -> None:
    process = _FakeProcess()
    transport = ACPTransport(process)
    try:
        handle = transport.request_async("session/prompt", {})
        assert handle.cancel() is True
        with pytest.raises(ACPRequestCancelled):
            handle.result(timeout=1)
        assert transport._pending == {}
        assert process.stdin.messages[-1] == {
            "jsonrpc": "2.0",
            "method": "$/cancelRequest",
            "params": {"id": handle.request_id},
        }
    finally:
        transport.close()


def test_malformed_jsonrpc_response_is_rejected() -> None:
    process = _FakeProcess()
    transport = ACPTransport(process)
    handle = transport.request_async("initialize", {})
    process.stdout.put(json.dumps({"jsonrpc": "1.0", "id": 1, "result": {}}) + "\n")

    with pytest.raises(ACPProtocolError, match="malformed"):
        handle.result(timeout=1)
    transport.close()


@pytest.mark.parametrize(
    "message",
    [
        {"jsonrpc": "2.0", "id": 1, "method": "server/request", "result": {}},
        {"jsonrpc": "2.0", "id": 1, "error": {"code": True, "message": "invalid"}},
    ],
)
def test_mixed_fields_and_boolean_error_codes_are_rejected(message) -> None:
    process = _FakeProcess()
    transport = ACPTransport(process)
    handle = transport.request_async("initialize", {})
    process.stdout.put(json.dumps(message) + "\n")

    with pytest.raises(ACPProtocolError):
        handle.result(timeout=1)
    transport.close()
