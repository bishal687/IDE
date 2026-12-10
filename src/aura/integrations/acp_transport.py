"""Thread-safe newline-delimited JSON-RPC transport for ACP subprocesses."""
from __future__ import annotations

import json
import subprocess
import threading
from collections import deque
from collections.abc import Callable
from concurrent.futures import Future
from concurrent.futures import TimeoutError as FutureTimeout
from dataclasses import dataclass
from typing import Any


class ACPTransportError(RuntimeError):
    """Base error for a failed ACP transport."""


class ACPTransportClosed(ACPTransportError):
    """Raised when an operation is attempted after transport shutdown."""


class ACPProtocolError(ACPTransportError):
    """Raised when the peer sends invalid JSON-RPC."""


class ACPRequestTimeout(ACPTransportError):
    """Raised when an ACP request does not complete before its deadline."""


class ACPRequestCancelled(ACPTransportError):
    """Raised when a pending ACP request is cancelled locally."""


@dataclass(frozen=True)
class ACPRemoteError(ACPTransportError):
    code: int
    message: str
    data: Any = None

    def __str__(self) -> str:
        return f"ACP error {self.code}: {self.message}"


@dataclass(frozen=True)
class ACPRequest:
    request_id: int
    future: Future[Any]
    _transport: ACPTransport

    def result(self, timeout: float | None = None) -> Any:
        try:
            return self.future.result(timeout=timeout)
        except FutureTimeout as exc:
            self._transport.cancel_request(
                self.request_id,
                ACPRequestTimeout(f"ACP request {self.request_id} timed out"),
            )
            raise ACPRequestTimeout(f"ACP request {self.request_id} timed out") from exc

    def cancel(self) -> bool:
        return self._transport.cancel_request(
            self.request_id,
            ACPRequestCancelled(f"ACP request {self.request_id} was cancelled"),
        )


class ACPTransport:
    """Owns JSON-RPC framing, concurrent responses, and process output readers."""

    def __init__(
        self,
        process: subprocess.Popen,
        *,
        on_notification: Callable[[dict[str, Any]], None] | None = None,
        on_server_request: Callable[[dict[str, Any]], None] | None = None,
        max_message_chars: int = 8 * 1024 * 1024,
    ) -> None:
        if process.stdin is None or process.stdout is None:
            raise ACPTransportError("ACP process must expose stdin and stdout")
        self.process = process
        self.on_notification = on_notification
        self.on_server_request = on_server_request
        self.max_message_chars = max_message_chars
        self._write_lock = threading.Lock()
        self._lock = threading.Lock()
        self._pending: dict[int, Future[Any]] = {}
        self._next_id = 0
        self._closed = threading.Event()
        self._closing = threading.Event()
        self._error: ACPTransportError | None = None
        self._stderr_tail: deque[str] = deque(maxlen=80)
        self._reader = threading.Thread(target=self._read_loop, name="acp-stdout", daemon=True)
        self._stderr_reader: threading.Thread | None = None
        self._reader.start()
        if process.stderr is not None:
            self._stderr_reader = threading.Thread(
                target=self._read_stderr, name="acp-stderr", daemon=True
            )
            self._stderr_reader.start()

    @property
    def is_open(self) -> bool:
        return not self._closed.is_set() and self.process.poll() is None

    @property
    def error(self) -> ACPTransportError | None:
        return self._error

    @property
    def stderr_tail(self) -> str:
        with self._lock:
            return "\n".join(self._stderr_tail)

    def request_async(self, method: str, params: dict[str, Any]) -> ACPRequest:
        if not isinstance(method, str) or not method:
            raise ValueError("JSON-RPC method must be a non-empty string")
        future: Future[Any] = Future()
        with self._lock:
            self._ensure_open_locked()
            self._next_id += 1
            request_id = self._next_id
            self._pending[request_id] = future
        try:
            self._send(
                {"jsonrpc": "2.0", "id": request_id, "method": method, "params": params}
            )
        except Exception as exc:
            with self._lock:
                self._pending.pop(request_id, None)
            if not future.done():
                future.set_exception(self._as_transport_error(exc))
        return ACPRequest(request_id, future, self)

    def request(
        self, method: str, params: dict[str, Any], timeout: float | None = 60.0
    ) -> Any:
        return self.request_async(method, params).result(timeout)

    def notify(self, method: str, params: dict[str, Any]) -> None:
        if not isinstance(method, str) or not method:
            raise ValueError("JSON-RPC method must be a non-empty string")
        self._send({"jsonrpc": "2.0", "method": method, "params": params})

    def respond(
        self,
        request_id: int | str,
        *,
        result: Any = None,
        error: dict[str, Any] | None = None,
    ) -> None:
        if error is not None:
            self._send({"jsonrpc": "2.0", "id": request_id, "error": error})
        else:
            self._send({"jsonrpc": "2.0", "id": request_id, "result": result})

    def cancel_request(
        self,
        request_id: int,
        reason: ACPTransportError,
        *,
        notify_peer: bool = True,
    ) -> bool:
        with self._lock:
            future = self._pending.pop(request_id, None)
        if future is None:
            return False
        if notify_peer and self.is_open:
            try:
                self.notify("$/cancelRequest", {"id": request_id})
            except ACPTransportError:
                pass
        if not future.done():
            future.set_exception(reason)
        return True

    def close(self, graceful_timeout: float = 3.0) -> None:
        if self._closing.is_set():
            return
        self._closing.set()
        self._fail(ACPTransportClosed("ACP transport is shutting down"))
        with self._write_lock:
            try:
                if self.process.stdin is not None:
                    self.process.stdin.close()
            except (OSError, ValueError):
                pass
        try:
            self.process.wait(timeout=graceful_timeout)
        except (subprocess.TimeoutExpired, OSError):
            from aura.integrations.kilo_process import terminate_process_tree

            terminate_process_tree(self.process, grace_period=graceful_timeout)
        self._reader.join(timeout=1.0)
        if self._stderr_reader is not None:
            self._stderr_reader.join(timeout=1.0)

    def _ensure_open_locked(self) -> None:
        if self._closed.is_set() or self.process.poll() is not None:
            raise self._error or ACPTransportClosed("ACP process is not running")

    @staticmethod
    def _as_transport_error(exc: Exception) -> ACPTransportError:
        if isinstance(exc, ACPTransportError):
            return exc
        return ACPTransportError(f"Unable to write to ACP process: {exc}")

    def _send(self, message: dict[str, Any]) -> None:
        try:
            payload = json.dumps(
                message, ensure_ascii=False, separators=(",", ":"), allow_nan=False
            )
        except (TypeError, ValueError) as exc:
            raise ACPProtocolError(f"ACP message is not JSON serializable: {exc}") from exc
        with self._write_lock:
            if self._closed.is_set() or self.process.poll() is not None:
                raise self._error or ACPTransportClosed("ACP process is not running")
            try:
                self.process.stdin.write(payload + "\n")
                self.process.stdin.flush()
            except (OSError, ValueError, BrokenPipeError) as exc:
                raise ACPTransportError(f"Unable to write to ACP process: {exc}") from exc

    def _read_loop(self) -> None:
        try:
            stdout = self.process.stdout
            if stdout is None:
                raise ACPTransportError("ACP process output stream is unavailable")
            while not self._closing.is_set():
                line = stdout.readline()
                if not line:
                    if not self._closing.is_set():
                        raise ACPTransportClosed(
                            "ACP process ended unexpectedly "
                            f"(exit code {self.process.poll()})"
                        )
                    return
                if isinstance(line, bytes):
                    line = line.decode("utf-8", errors="replace")
                if len(line) > self.max_message_chars:
                    raise ACPProtocolError("ACP message exceeded the configured size limit")
                self._dispatch(self._parse_message(line))
        except ACPTransportError as exc:
            if not self._closing.is_set():
                self._fail(exc)
        except Exception as exc:
            if not self._closing.is_set():
                self._fail(ACPTransportError(f"ACP reader failed: {exc}"))

    def _parse_message(self, line: str) -> dict[str, Any]:
        try:
            message = json.loads(line)
        except json.JSONDecodeError as exc:
            preview = line[:120].strip().replace("\r", " ").replace("\n", " ")
            raise ACPProtocolError(f"ACP emitted invalid JSON: {preview!r}") from exc
        if not isinstance(message, dict) or message.get("jsonrpc") != "2.0":
            raise ACPProtocolError("ACP emitted a malformed JSON-RPC message")
        has_id = "id" in message
        has_method = "method" in message
        if has_method:
            if "result" in message or "error" in message:
                raise ACPProtocolError("ACP request contains response fields")
            if not isinstance(message["method"], str) or not message["method"]:
                raise ACPProtocolError("ACP message has an invalid method")
            if "params" in message and not isinstance(message["params"], dict):
                raise ACPProtocolError("ACP message params must be an object")
            if has_id and not self._valid_id(message["id"]):
                raise ACPProtocolError("ACP server request has an invalid ID")
        elif has_id:
            if not self._valid_id(message["id"]):
                raise ACPProtocolError("ACP response has an invalid ID")
            has_result = "result" in message
            has_error = "error" in message
            if has_result == has_error:
                raise ACPProtocolError("ACP response must contain exactly one of result or error")
            if has_error:
                error = message["error"]
                if (
                    not isinstance(error, dict)
                    or not isinstance(error.get("code"), int)
                    or isinstance(error.get("code"), bool)
                ):
                    raise ACPProtocolError("ACP response has a malformed error object")
                if not isinstance(error.get("message"), str):
                    raise ACPProtocolError("ACP response error has no message")
        else:
            raise ACPProtocolError("ACP message is neither a request nor a response")
        return message

    @staticmethod
    def _valid_id(value: Any) -> bool:
        return isinstance(value, (int, str)) and not isinstance(value, bool)

    def _dispatch(self, message: dict[str, Any]) -> None:
        if "method" in message:
            callback = self.on_server_request if "id" in message else self.on_notification
            if callback is not None:
                callback(message)
            elif "id" in message:
                self.respond(
                    message["id"],
                    error={"code": -32601, "message": "Unsupported client method"},
                )
            return

        request_id = message["id"]
        with self._lock:
            future = self._pending.pop(request_id, None)
        if future is None or future.done():
            return
        if "error" in message:
            error = message["error"]
            future.set_exception(ACPRemoteError(error["code"], error["message"], error.get("data")))
        else:
            future.set_result(message["result"])

    def _read_stderr(self) -> None:
        stderr = self.process.stderr
        if stderr is None:
            return
        try:
            for line in stderr:
                with self._lock:
                    self._stderr_tail.append(str(line).rstrip())
        except (OSError, ValueError):
            return

    def _fail(self, error: ACPTransportError) -> None:
        with self._lock:
            if self._closed.is_set():
                return
            self._error = error
            self._closed.set()
            pending = list(self._pending.values())
            self._pending.clear()
        for future in pending:
            if not future.done():
                future.set_exception(error)
