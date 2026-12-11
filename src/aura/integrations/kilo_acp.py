"""Capability-aware ACP v1 client for the installed Kilo CLI."""
from __future__ import annotations

import threading
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, TypeAlias

from aura.integrations.acp_transport import (
    ACPRemoteError,
    ACPRequest,
    ACPRequestCancelled,
    ACPRequestTimeout,
    ACPTransport,
    ACPTransportClosed,
    ACPTransportError,
)
from aura.integrations.kilo_process import launch_acp_process


class KiloACPError(RuntimeError):
    """Base error for Kilo ACP protocol and lifecycle failures."""


class ACPUnsupportedOperation(KiloACPError):
    """Raised when Kilo did not advertise a requested ACP operation."""


class KiloACPAuthenticationRequired(KiloACPError):
    """Raised when Kilo reports that local authentication is required."""


@dataclass(frozen=True)
class ACPOption:
    option_id: str
    name: str
    kind: str = ""

    @classmethod
    def from_payload(cls, payload: dict[str, Any]) -> ACPOption:
        return cls(
            option_id=str(payload.get("optionId", "")),
            name=str(payload.get("name", payload.get("label", ""))),
            kind=str(payload.get("kind", "")),
        )


@dataclass(frozen=True)
class ACPAuthMethod:
    method_id: str
    name: str
    kind: str = ""
    description: str = ""


@dataclass(frozen=True)
class ACPErrorInfo:
    code: int | None
    message: str
    data: Any = None


@dataclass(frozen=True)
class AgentMessageStart:
    session_id: str


@dataclass(frozen=True)
class AgentMessageDelta:
    session_id: str
    text: str
    replayed: bool = False


@dataclass(frozen=True)
class AgentThoughtDelta:
    session_id: str
    text: str
    replayed: bool = False


@dataclass(frozen=True)
class AgentMessageComplete:
    session_id: str
    stop_reason: str


@dataclass(frozen=True)
class ToolCallStart:
    session_id: str
    tool_call_id: str
    title: str
    raw_input: Any = None
    data: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class ToolCallUpdate:
    session_id: str
    tool_call_id: str
    title: str
    status: str
    raw_input: Any = None
    raw_output: Any = None
    data: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class ToolCallComplete:
    session_id: str
    tool_call_id: str
    title: str
    raw_output: Any = None
    data: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class ToolFailure:
    session_id: str
    tool_call_id: str
    title: str
    message: str
    data: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class PlanUpdate:
    session_id: str
    steps: tuple[dict[str, Any], ...]


@dataclass(frozen=True)
class PermissionRequest:
    request_id: int | str
    session_id: str
    tool_call: dict[str, Any]
    options: tuple[ACPOption, ...]

    @property
    def title(self) -> str:
        return str(
            self.tool_call.get("title")
            or self.tool_call.get("name")
            or self.tool_call.get("kind")
            or "Kilo tool action"
        )

    @property
    def operation(self) -> str:
        return str(
            self.tool_call.get("kind")
            or self.tool_call.get("name")
            or "kilo_tool"
        )


@dataclass(frozen=True)
class SessionUpdate:
    session_id: str
    update_kind: str
    data: dict[str, Any]
    replayed: bool = False


@dataclass(frozen=True)
class SessionStatus:
    session_id: str
    status: str
    data: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class RuntimeErrorEvent:
    session_id: str
    error: ACPErrorInfo


@dataclass(frozen=True)
class TaskCancelled:
    session_id: str
    reason: str = "cancelled"


@dataclass(frozen=True)
class TaskCompleted:
    session_id: str
    stop_reason: str


ACPEvent: TypeAlias = (
    AgentMessageStart
    | AgentMessageDelta
    | AgentThoughtDelta
    | AgentMessageComplete
    | ToolCallStart
    | ToolCallUpdate
    | ToolCallComplete
    | ToolFailure
    | PlanUpdate
    | PermissionRequest
    | SessionUpdate
    | SessionStatus
    | RuntimeErrorEvent
    | TaskCancelled
    | TaskCompleted
)


@dataclass(frozen=True)
class ACPCapabilities:
    protocol_version: int
    agent_name: str
    runtime_version: str
    load_session: bool
    list_sessions: bool
    close_session: bool
    fork_session: bool
    set_mode: bool
    auth_status: bool
    raw_agent: dict[str, Any] = field(default_factory=dict)
    auth_methods: tuple[ACPAuthMethod, ...] = ()


@dataclass(frozen=True)
class ACPHealth:
    connected: bool
    initialized: bool
    process_id: int | None
    protocol_version: int | None
    runtime_version: str
    auth_status: str
    error: str = ""
    diagnostics: str = ""


@dataclass(frozen=True)
class ACPPromptResult:
    session_id: str
    stop_reason: str
    elapsed_seconds: float
    first_event_seconds: float | None

    @property
    def exit_code(self) -> int:
        return 0 if self.stop_reason == "end_turn" else 1


@dataclass
class _SessionState:
    cwd: str
    result: dict[str, Any]
    selected_mode: str = ""
    selected_model: str = ""


class KiloACPClient:
    """ACP v1 lifecycle and structured events; all blocking calls belong off the UI thread."""

    def __init__(
        self,
        binary: str = "kilo",
        *,
        startup_timeout: float = 15.0,
        request_timeout: float = 120.0,
        prompt_timeout: float = 1800.0,
        cancel_grace_period: float = 8.0,
        on_event: Callable[[ACPEvent], None] | None = None,
        on_permission: Callable[[PermissionRequest], None] | None = None,
    ) -> None:
        self.binary = binary
        self.startup_timeout = startup_timeout
        self.request_timeout = request_timeout
        self.prompt_timeout = prompt_timeout
        self.cancel_grace_period = cancel_grace_period
        self.on_event = on_event
        self.on_permission = on_permission
        self.process: Any | None = None
        self.transport: ACPTransport | None = None
        self.capabilities: ACPCapabilities | None = None
        self.agent_capabilities: dict[str, Any] = {}
        self.agent_info: dict[str, Any] = {}
        self.auth_status = "unknown"
        self.current_session_id = ""
        self.cwd = ""
        self._sessions: dict[str, _SessionState] = {}
        self._permissions: dict[int | str, PermissionRequest] = {}
        self._replay_sessions: set[str] = set()
        self._lock = threading.RLock()
        self._prompt_request: ACPRequest | None = None
        self._prompt_session_id = ""
        self._prompt_cancelled = False
        self._cancel_requested_at: float | None = None
        self._cancel_timer: threading.Timer | None = None
        self._prompt_started_at: float | None = None
        self._first_event_seconds: float | None = None
        self.timings: dict[str, float] = {}

    @property
    def connected(self) -> bool:
        transport = self.transport
        return transport is not None and transport.is_open

    @property
    def initialized(self) -> bool:
        return self.connected and self.capabilities is not None

    def connect(self, cwd: str) -> None:
        if self.connected:
            return
        if self.transport is not None:
            self.shutdown()
        working_directory = str(Path(cwd).resolve())
        started = time.perf_counter()
        process = launch_acp_process(self.binary, cwd=working_directory)
        try:
            transport = ACPTransport(
                process,
                on_notification=self._on_notification,
                on_server_request=self._on_server_request,
            )
        except Exception:
            process.kill()
            process.wait(timeout=5)
            raise
        self.process = process
        self.transport = transport
        self.cwd = working_directory
        self.timings["process_start"] = time.perf_counter() - started

    def initialize(self) -> ACPCapabilities:
        transport = self._require_transport()
        started = time.perf_counter()
        try:
            result = transport.request(
                "initialize",
                {
                    "protocolVersion": 1,
                    "clientCapabilities": {},
                    "clientInfo": {"name": "KALI IDE", "version": "0.2.0"},
                },
                timeout=self.startup_timeout,
            )
            if not isinstance(result, dict):
                raise KiloACPError("Kilo ACP initialize returned a non-object response")
            version = result.get("protocolVersion")
            if version != 1:
                raise KiloACPError(
                    f"Kilo ACP protocol version {version!r} is not supported; KALI requires ACP v1."
                )
            capabilities = result.get("agentCapabilities")
            if not isinstance(capabilities, dict):
                raise KiloACPError("Kilo ACP did not return agent capabilities")
            agent_info = result.get("agentInfo")
            if not isinstance(agent_info, dict):
                agent_info = {}
            auth_methods_payload = result.get("authMethods", [])
            auth_methods = self._parse_auth_methods(auth_methods_payload)
            self.agent_capabilities = capabilities
            self.agent_info = agent_info
            self.capabilities = ACPCapabilities(
                protocol_version=1,
                agent_name=str(agent_info.get("name", "Kilo")),
                runtime_version=str(agent_info.get("version", "")),
                load_session=bool(capabilities.get("loadSession", False)),
                list_sessions=self._supports(capabilities.get("sessionCapabilities"), "list"),
                close_session=self._supports(capabilities.get("sessionCapabilities"), "close"),
                fork_session=self._supports(capabilities.get("sessionCapabilities"), "fork"),
                set_mode=(
                    self._supports(capabilities.get("sessionCapabilities"), "setMode")
                    or self._supports(capabilities.get("sessionCapabilities"), "modes")
                ),
                auth_status=self._auth_status_supported(result, capabilities),
                raw_agent=dict(capabilities),
                auth_methods=auth_methods,
            )
            self.auth_status = "unknown"
            transport.notify("initialized", {})
        except Exception:
            self.shutdown()
            raise
        self.timings["initialize"] = time.perf_counter() - started
        return self.capabilities

    def authenticate(self, method_id: str) -> dict[str, Any]:
        capabilities = self.get_capabilities()
        method = next((item for item in capabilities.auth_methods if item.method_id == method_id), None)
        if method is None:
            raise ACPUnsupportedOperation(f"Authentication method was not advertised: {method_id}")
        if method.kind.lower() == "terminal":
            raise ACPUnsupportedOperation(
                "This authentication method requires an interactive terminal. "
                "Run `kilo auth login` and retry."
            )
        if method.kind.lower() != "agent":
            raise ACPUnsupportedOperation(
                "Kilo did not identify this authentication method as agent-handled; "
                "KALI will not send it over ACP."
            )
        result = self._request("authenticate", {"methodId": method_id})
        if not isinstance(result, dict):
            raise KiloACPError("Kilo ACP authenticate returned an invalid response")
        if result.get("authenticated") is False or result.get("success") is False:
            self.auth_status = "unauthenticated"
            raise KiloACPAuthenticationRequired("Kilo did not confirm authentication.")
        self.auth_status = "authenticated"
        return result

    def get_auth_status(self) -> dict[str, Any] | None:
        capabilities = self.get_capabilities()
        if not capabilities.auth_status:
            return None
        result = self._request("auth/status", {})
        if not isinstance(result, dict):
            raise KiloACPError("Kilo ACP auth/status returned an invalid response")
        status = result.get("status")
        if isinstance(status, str):
            self.auth_status = status
        elif result.get("authenticated") is True:
            self.auth_status = "authenticated"
        elif result.get("authenticated") is False:
            self.auth_status = "unauthenticated"
        return result

    def create_session(self, cwd: str) -> dict[str, Any]:
        self._require_initialized()
        working_directory = str(Path(cwd).resolve())
        started = time.perf_counter()
        result = self._request(
            "session/new",
            {"cwd": working_directory, "mcpServers": []},
        )
        state = self._register_session(result, working_directory)
        self.current_session_id = self._session_id(result)
        self.timings["session_new"] = time.perf_counter() - started
        return dict(state.result)

    def load_session(
        self, session_id: str, cwd: str, *, replay_events: bool = False
    ) -> dict[str, Any]:
        if not self.get_capabilities().load_session:
            raise ACPUnsupportedOperation("Kilo did not advertise session/load support")
        if (
            not replay_events
            and self.current_session_id == session_id
            and session_id in self._sessions
        ):
            return dict(self._sessions[session_id].result)
        working_directory = str(Path(cwd).resolve())
        started = time.perf_counter()
        if replay_events:
            with self._lock:
                self._replay_sessions.add(session_id)
        try:
            result = self._request(
                "session/load",
                {"sessionId": session_id, "cwd": working_directory, "mcpServers": []},
            )
        finally:
            with self._lock:
                self._replay_sessions.discard(session_id)
        state = self._register_session(result, working_directory, expected_id=session_id)
        self.current_session_id = session_id
        self.timings["session_load"] = time.perf_counter() - started
        return dict(state.result)

    def send_prompt(
        self,
        session_id: str,
        prompt: str,
        *,
        timeout: float | None = None,
    ) -> ACPPromptResult:
        transport = self._require_initialized()
        if session_id not in self._sessions:
            raise KiloACPError(f"Kilo session is not open: {session_id}")
        started = time.perf_counter()
        self._first_event_seconds = None
        self._prompt_started_at = started
        with self._lock:
            self._prompt_cancelled = False
            self._prompt_session_id = session_id
            self._cancel_requested_at = None
        self._emit(AgentMessageStart(session_id))
        try:
            handle = transport.request_async(
                "session/prompt",
                {
                    "sessionId": session_id,
                    "prompt": [{"type": "text", "text": prompt}],
                },
            )
        except Exception:
            with self._lock:
                self._prompt_session_id = ""
                self._prompt_cancelled = False
                self._cancel_requested_at = None
            raise
        with self._lock:
            self._prompt_request = handle
            cancel_pending = self._prompt_cancelled
        if cancel_pending:
            self._dispatch_prompt_cancel(session_id, handle)
        try:
            result = handle.result(self.prompt_timeout if timeout is None else timeout)
            if not isinstance(result, dict):
                raise KiloACPError("Kilo ACP session/prompt returned an invalid response")
            stop_reason = str(result.get("stopReason", ""))
            self._emit(AgentMessageComplete(session_id, stop_reason))
            if stop_reason == "cancelled" or self._prompt_cancelled:
                self._record_cancel_latency()
                self._emit(TaskCancelled(session_id, stop_reason or "cancelled"))
            else:
                self._emit(TaskCompleted(session_id, stop_reason))
            return ACPPromptResult(
                session_id=session_id,
                stop_reason=stop_reason,
                elapsed_seconds=time.perf_counter() - started,
                first_event_seconds=self._first_event_seconds,
            )
        except ACPRequestCancelled as exc:
            if not self._prompt_cancelled:
                self._emit(
                    RuntimeErrorEvent(session_id, ACPErrorInfo(None, str(exc)))
                )
                raise
            self._record_cancel_latency()
            self._emit(TaskCancelled(session_id))
            return ACPPromptResult(
                session_id=session_id,
                stop_reason="cancelled",
                elapsed_seconds=time.perf_counter() - started,
                first_event_seconds=self._first_event_seconds,
            )
        except ACPRequestTimeout as exc:
            with self._lock:
                self._prompt_cancelled = True
                transport = self.transport
            if transport is not None and transport.is_open:
                try:
                    transport.notify("session/cancel", {"sessionId": session_id})
                except ACPTransportError:
                    pass
                transport.close(graceful_timeout=1.0)
            self._record_cancel_latency()
            info = self._error_info(exc)
            self._emit(RuntimeErrorEvent(session_id, info))
            raise
        except ACPRemoteError as exc:
            auth_error = self._authentication_error(exc)
            if auth_error is not None:
                self.auth_status = "unauthenticated"
                self._emit(RuntimeErrorEvent(session_id, self._error_info(auth_error)))
                raise auth_error from exc
            self._emit(RuntimeErrorEvent(session_id, self._error_info(exc)))
            raise
        except Exception as exc:
            self._emit(RuntimeErrorEvent(session_id, self._error_info(exc)))
            raise
        finally:
            with self._lock:
                if self._prompt_request is handle:
                    self._prompt_request = None
                    self._prompt_session_id = ""
                    self._prompt_cancelled = False
                timer = self._cancel_timer
                self._cancel_timer = None
            if timer is not None:
                timer.cancel()

    def cancel_prompt(self) -> None:
        with self._lock:
            session_id = self._prompt_session_id
            request = self._prompt_request
            if not session_id:
                return
            self._prompt_cancelled = True
            if self._cancel_requested_at is None:
                self._cancel_requested_at = time.perf_counter()
            if request is None:
                return
            if self._cancel_timer is not None:
                self._cancel_timer.cancel()
                self._cancel_timer = None
        self._dispatch_prompt_cancel(session_id, request)

    def _dispatch_prompt_cancel(self, session_id: str, request: ACPRequest) -> None:
        transport = self.transport
        try:
            if transport is not None and transport.is_open:
                transport.notify("session/cancel", {"sessionId": session_id})
        except ACPTransportError:
            request.cancel()
            if transport is not None:
                transport.close(graceful_timeout=1.0)
            return
        timer = threading.Timer(
            self.cancel_grace_period, self._force_cancel_prompt, args=(request,)
        )
        timer.daemon = True
        with self._lock:
            if self._prompt_request is request:
                self._cancel_timer = timer
                timer.start()

    def set_mode(self, session_id: str, mode_id: str) -> dict[str, Any]:
        state = self._session(session_id)
        option = self._config_option(state.result, "mode")
        if option is not None:
            self._ensure_option_value(option, mode_id, "mode")
            result = self._request(
                "session/set_config_option",
                {"sessionId": session_id, "configId": "mode", "value": mode_id},
            )
        else:
            mode_ids = self._available_mode_ids(state.result)
            if not mode_ids and not self.get_capabilities().set_mode:
                raise ACPUnsupportedOperation("Kilo did not advertise session mode support")
            if mode_ids and mode_id not in mode_ids:
                raise KiloACPError(f"The requested Kilo mode is not available: {mode_id}")
            result = self._request(
                "session/set_mode", {"sessionId": session_id, "modeId": mode_id}
            )
        if isinstance(result, dict):
            state.result.update(result)
        state.selected_mode = mode_id
        return dict(state.result)

    def set_model(self, session_id: str, model_id: str) -> dict[str, Any]:
        if not model_id:
            return dict(self._session(session_id).result)
        state = self._session(session_id)
        option = self._config_option(state.result, "model")
        if option is None:
            raise ACPUnsupportedOperation("Kilo did not expose a selectable model")
        self._ensure_option_value(option, model_id, "model")
        if option.get("currentValue") != model_id:
            result = self._request(
                "session/set_config_option",
                {"sessionId": session_id, "configId": "model", "value": model_id},
            )
            if isinstance(result, dict):
                state.result.update(result)
        state.selected_model = model_id
        return dict(state.result)

    def list_sessions(self, cwd: str) -> list[dict[str, Any]]:
        if not self.get_capabilities().list_sessions:
            raise ACPUnsupportedOperation("Kilo did not advertise session/list support")
        working_directory = str(Path(cwd).resolve())
        sessions: list[dict[str, Any]] = []
        cursor: str | None = None
        seen_cursors: set[str] = set()
        while True:
            params: dict[str, Any] = {"cwd": working_directory}
            if cursor is not None:
                params["cursor"] = cursor
            result = self._request("session/list", params)
            if not isinstance(result, dict) or not isinstance(result.get("sessions"), list):
                raise KiloACPError("Kilo ACP session/list returned an invalid response")
            sessions.extend(
                item for item in result["sessions"] if isinstance(item, dict)
            )
            next_cursor = result.get("nextCursor")
            if not isinstance(next_cursor, str) or not next_cursor or next_cursor in seen_cursors:
                return sessions
            seen_cursors.add(next_cursor)
            cursor = next_cursor

    def close_session(self, session_id: str) -> None:
        if not self.get_capabilities().close_session:
            raise ACPUnsupportedOperation("Kilo did not advertise session/close support")
        self._request("session/close", {"sessionId": session_id})
        self._sessions.pop(session_id, None)
        if self.current_session_id == session_id:
            self.current_session_id = ""

    def fork_session(self, session_id: str, cwd: str) -> dict[str, Any]:
        if not self.get_capabilities().fork_session:
            raise ACPUnsupportedOperation("Kilo did not advertise session/fork support")
        result = self._request(
            "session/fork",
            {"sessionId": session_id, "cwd": str(Path(cwd).resolve())},
        )
        if not isinstance(result, dict) or not self._session_id(result):
            raise KiloACPError("Kilo ACP session/fork did not return a session ID")
        self._register_session(result, str(Path(cwd).resolve()))
        self.current_session_id = self._session_id(result)
        return result

    def resolve_permission(self, request_id: int | str, option_id: str | None) -> None:
        with self._lock:
            request = self._permissions.pop(request_id, None)
        if request is None:
            raise KiloACPError(f"Unknown or expired Kilo permission request: {request_id}")
        offered = {option.option_id for option in request.options}
        outcome = (
            {"outcome": "selected", "optionId": option_id}
            if option_id and option_id in offered
            else {"outcome": "cancelled"}
        )
        transport = self._require_transport()
        transport.respond(request_id, result={"outcome": outcome})

    def get_capabilities(self) -> ACPCapabilities:
        if self.capabilities is None:
            raise KiloACPError("Kilo ACP has not been initialized")
        return self.capabilities

    def get_health(self) -> ACPHealth:
        process = self.process
        transport = self.transport
        is_connected = transport is not None and transport.is_open
        error = ""
        if transport is not None and transport.error is not None:
            error = str(transport.error)
        return ACPHealth(
            connected=is_connected,
            initialized=self.initialized,
            process_id=getattr(process, "pid", None) if process is not None else None,
            protocol_version=self.capabilities.protocol_version if self.capabilities else None,
            runtime_version=self.capabilities.runtime_version if self.capabilities else "",
            auth_status=self.auth_status,
            error=error,
            diagnostics=transport.stderr_tail if transport is not None else "",
        )

    def shutdown(self) -> None:
        with self._lock:
            timer = self._cancel_timer
            self._cancel_timer = None
            transport = self.transport
            self.transport = None
            self.process = None
            self.capabilities = None
            self.auth_status = "unknown"
            self._prompt_request = None
            self._prompt_session_id = ""
            self._prompt_cancelled = False
            self._cancel_requested_at = None
            self._permissions.clear()
            self._sessions.clear()
            self.current_session_id = ""
            self.cwd = ""
        if timer is not None:
            timer.cancel()
        if transport is not None:
            transport.close()

    def reconnect(self, cwd: str) -> ACPCapabilities:
        self.shutdown()
        self.connect(cwd)
        return self.initialize()

    def _on_notification(self, message: dict[str, Any]) -> None:
        method = message.get("method")
        params = message.get("params", {})
        if method != "session/update" or not isinstance(params, dict):
            return
        update = params.get("update")
        if not isinstance(update, dict):
            return
        session_id = str(params.get("sessionId", self.current_session_id))
        with self._lock:
            replayed = session_id in self._replay_sessions
            if self._prompt_started_at is not None and self._first_event_seconds is None:
                self._first_event_seconds = time.perf_counter() - self._prompt_started_at
        for event in self._map_update(session_id, update, replayed):
            self._emit(event)

    def _on_server_request(self, message: dict[str, Any]) -> None:
        method = message.get("method")
        params = message.get("params", {})
        request_id = message.get("id")
        if method != "session/request_permission":
            self._require_transport().respond(
                request_id,
                error={"code": -32601, "message": f"Unsupported client method: {method}"},
            )
            return
        if not isinstance(params, dict) or not self._valid_id(request_id):
            self._require_transport().respond(
                request_id,
                error={"code": -32602, "message": "Malformed permission request"},
            )
            return
        tool_call = params.get("toolCall")
        options = params.get("options")
        if not isinstance(tool_call, dict) or not isinstance(options, list):
            self._require_transport().respond(
                request_id,
                error={"code": -32602, "message": "Malformed permission request"},
            )
            return
        permission = PermissionRequest(
            request_id=request_id,
            session_id=str(params.get("sessionId", self.current_session_id)),
            tool_call=dict(tool_call),
            options=tuple(
                ACPOption.from_payload(option)
                for option in options
                if isinstance(option, dict) and option.get("optionId")
            ),
        )
        with self._lock:
            self._permissions[request_id] = permission
        self._emit(permission)
        if self.on_permission is None:
            self.resolve_permission(request_id, None)
        else:
            self.on_permission(permission)

    def _map_update(
        self, session_id: str, update: dict[str, Any], replayed: bool
    ) -> list[ACPEvent]:
        kind = str(update.get("sessionUpdate", "unknown"))
        if kind == "agent_message_chunk":
            content = update.get("content")
            text = content.get("text", "") if isinstance(content, dict) else ""
            return [AgentMessageDelta(session_id, str(text), replayed)]
        if kind == "agent_thought_chunk":
            content = update.get("content")
            text = content.get("text", "") if isinstance(content, dict) else ""
            return [AgentThoughtDelta(session_id, str(text), replayed)]
        if kind in {"tool_call", "tool_call_update"}:
            tool_call_id = str(update.get("toolCallId", ""))
            title = str(update.get("title", update.get("name", "Tool")))
            status = str(update.get("status", "in_progress")).lower()
            raw_input = update.get("rawInput")
            raw_output = update.get("rawOutput")
            if status in {"failed", "error"} or update.get("error"):
                message = update.get("error")
                if isinstance(message, dict):
                    message = message.get("message", str(message))
                return [
                    ToolFailure(
                        session_id,
                        tool_call_id,
                        title,
                        str(message or "Tool failed"),
                        dict(update),
                    )
                ]
            if status in {"completed", "complete", "done"}:
                return [
                    ToolCallComplete(
                        session_id, tool_call_id, title, raw_output, dict(update)
                    )
                ]
            if kind == "tool_call":
                return [
                    ToolCallStart(
                        session_id, tool_call_id, title, raw_input, dict(update)
                    )
                ]
            return [
                ToolCallUpdate(
                    session_id,
                    tool_call_id,
                    title,
                    status,
                    raw_input,
                    raw_output,
                    dict(update),
                )
            ]
        if kind == "plan":
            entries = update.get("entries", [])
            return [
                PlanUpdate(
                    session_id,
                    tuple(dict(item) for item in entries if isinstance(item, dict))
                    if isinstance(entries, list)
                    else (),
                )
            ]
        if kind == "session_info_update":
            status = str(update.get("status", "updated"))
            return [
                SessionStatus(session_id, status, dict(update)),
                SessionUpdate(session_id, kind, dict(update), replayed),
            ]
        if kind == "current_mode_update":
            mode_id = str(update.get("currentModeId") or update.get("modeId") or "")
            if session_id in self._sessions and mode_id:
                self._sessions[session_id].selected_mode = mode_id
            return [
                SessionStatus(session_id, f"mode:{mode_id}" if mode_id else "mode_updated", dict(update)),
                SessionUpdate(session_id, kind, dict(update), replayed),
            ]
        if kind == "config_option_update":
            if session_id in self._sessions and isinstance(update.get("configOptions"), list):
                self._sessions[session_id].result["configOptions"] = list(update["configOptions"])
            return [SessionUpdate(session_id, kind, dict(update), replayed)]
        return [SessionUpdate(session_id, kind, dict(update), replayed)]

    def _register_session(
        self,
        result: Any,
        cwd: str,
        *,
        expected_id: str = "",
    ) -> _SessionState:
        if not isinstance(result, dict):
            raise KiloACPError("Kilo ACP session operation returned an invalid response")
        session_id = self._session_id(result) or expected_id
        if not session_id:
            raise KiloACPError("Kilo ACP did not return a session ID")
        if expected_id and session_id != expected_id:
            raise KiloACPError("Kilo ACP loaded a different session than requested")
        state = _SessionState(cwd=cwd, result=dict(result))
        self._sessions[session_id] = state
        return state

    def _session(self, session_id: str) -> _SessionState:
        try:
            return self._sessions[session_id]
        except KeyError as exc:
            raise KiloACPError(f"Kilo session is not open: {session_id}") from exc

    def _request(self, method: str, params: dict[str, Any]) -> Any:
        transport = self._require_initialized()
        try:
            return transport.request(method, params, timeout=self.request_timeout)
        except ACPRequestTimeout:
            self.shutdown()
            raise
        except ACPRemoteError as exc:
            auth_error = self._authentication_error(exc)
            if auth_error is not None:
                self.auth_status = "unauthenticated"
                raise auth_error from exc
            raise

    @staticmethod
    def _authentication_error(exc: ACPRemoteError) -> KiloACPAuthenticationRequired | None:
        text = f"{exc.message} {exc.data}".lower()
        if any(
            marker in text
            for marker in (
                "auth_required",
                "authentication",
                "not authenticated",
                "unauthorized",
                "sign in",
                "login required",
            )
        ):
            return KiloACPAuthenticationRequired(
                "Kilo authentication is required. Run `kilo auth login` and retry."
            )
        return None

    def _require_transport(self) -> ACPTransport:
        transport = self.transport
        if transport is None or not transport.is_open:
            error = transport.error if transport is not None else None
            raise error or ACPTransportClosed("Kilo ACP is not connected")
        return transport

    def _require_initialized(self) -> ACPTransport:
        transport = self._require_transport()
        if self.capabilities is None:
            raise KiloACPError("Kilo ACP has not been initialized")
        return transport

    def _emit(self, event: ACPEvent) -> None:
        callback = self.on_event
        if callback is not None:
            callback(event)

    def _force_cancel_prompt(self, request: ACPRequest) -> None:
        with self._lock:
            if self._prompt_request is not request:
                return
            transport = self.transport
        request.cancel()
        if transport is not None:
            transport.close(graceful_timeout=1.0)

    def _record_cancel_latency(self) -> None:
        with self._lock:
            started = getattr(self, "_cancel_requested_at", None)
            self._cancel_requested_at = None
        if started is not None:
            self.timings["cancel_latency"] = time.perf_counter() - started

    @staticmethod
    def _valid_id(value: Any) -> bool:
        return isinstance(value, (int, str)) and not isinstance(value, bool)

    @staticmethod
    def _session_id(result: Any) -> str:
        return str(result.get("sessionId", "")) if isinstance(result, dict) else ""

    @staticmethod
    def _parse_auth_methods(payload: Any) -> tuple[ACPAuthMethod, ...]:
        if not isinstance(payload, list):
            return ()
        methods = []
        for item in payload:
            if not isinstance(item, dict) or not item.get("id"):
                continue
            methods.append(
                ACPAuthMethod(
                    method_id=str(item["id"]),
                    name=str(item.get("name", item["id"])),
                    kind=str(item.get("type", item.get("kind", ""))),
                    description=str(item.get("description", "")),
                )
            )
        return tuple(methods)

    @staticmethod
    def _supports(container: Any, key: str) -> bool:
        return (
            isinstance(container, dict)
            and key in container
            and container[key] is not False
            and container[key] is not None
        )

    @classmethod
    def _auth_status_supported(
        cls, initialize_result: dict[str, Any], agent_capabilities: dict[str, Any]
    ) -> bool:
        if cls._supports(agent_capabilities, "authStatus"):
            return True
        for key in ("authCapabilities", "authenticationCapabilities"):
            auth = initialize_result.get(key, agent_capabilities.get(key))
            if cls._supports(auth, "status"):
                return True
        return False

    @staticmethod
    def _config_option(result: dict[str, Any], option_id: str) -> dict[str, Any] | None:
        options = result.get("configOptions")
        if not isinstance(options, list):
            return None
        return next(
            (
                option
                for option in options
                if isinstance(option, dict) and option.get("id") == option_id
            ),
            None,
        )

    @staticmethod
    def _ensure_option_value(option: dict[str, Any], value: str, label: str) -> None:
        available: set[str] = set()
        options = option.get("options", [])
        if isinstance(options, list):
            for item in options:
                if not isinstance(item, dict):
                    continue
                nested = item.get("options")
                if isinstance(nested, list):
                    available.update(
                        str(child["value"])
                        for child in nested
                        if isinstance(child, dict) and "value" in child
                    )
                elif "value" in item:
                    available.add(str(item["value"]))
        if value not in available:
            raise KiloACPError(f"The selected Kilo {label} is not available in ACP: {value}")

    @staticmethod
    def _available_mode_ids(result: dict[str, Any]) -> set[str]:
        modes = result.get("modes")
        if isinstance(modes, dict):
            available = modes.get("availableModes")
            if isinstance(available, list):
                return {
                    str(item["id"])
                    for item in available
                    if isinstance(item, dict) and item.get("id")
                }
        return set()

    @staticmethod
    def extract_session_options(
        result: dict[str, Any],
    ) -> tuple[list[tuple[str, str]], str, list[tuple[str, str]], str]:
        """Return (modes, current_mode, models, current_model) from session payload."""
        modes: list[tuple[str, str]] = []
        current_mode = ""
        models: list[tuple[str, str]] = []
        current_model = ""

        def _collect_option_choices(option: dict[str, Any], out: list[tuple[str, str]]) -> None:
            seen = {item[0] for item in out}
            for item in option.get("options", []) or []:
                if not isinstance(item, dict):
                    continue
                nested = item.get("options")
                if isinstance(nested, list):
                    for child in nested:
                        if isinstance(child, dict) and "value" in child:
                            val = str(child["value"])
                            if val not in seen:
                                seen.add(val)
                                out.append((val, str(child.get("name") or child.get("label") or val)))
                elif "value" in item:
                    val = str(item["value"])
                    if val not in seen:
                        seen.add(val)
                        out.append((val, str(item.get("name") or item.get("label") or val)))

        mode_opt = KiloACPClient._config_option(result, "mode")
        if mode_opt is not None:
            current_mode = str(mode_opt.get("currentValue", ""))
            _collect_option_choices(mode_opt, modes)
        modes_obj = result.get("modes")
        if isinstance(modes_obj, dict):
            if not current_mode:
                current_mode = str(modes_obj.get("currentModeId", ""))
            seen_m = {m[0] for m in modes}
            for item in modes_obj.get("availableModes", []) or []:
                if isinstance(item, dict) and item.get("id"):
                    mid = str(item["id"])
                    if mid not in seen_m:
                        seen_m.add(mid)
                        modes.append((mid, str(item.get("name") or mid)))

        model_opt = KiloACPClient._config_option(result, "model")
        if model_opt is not None:
            current_model = str(model_opt.get("currentValue", ""))
            _collect_option_choices(model_opt, models)

        return modes, current_mode, models, current_model

    @staticmethod
    def _error_info(exc: Exception) -> ACPErrorInfo:
        if isinstance(exc, ACPRemoteError):
            return ACPErrorInfo(exc.code, exc.message, exc.data)
        return ACPErrorInfo(None, str(exc))
