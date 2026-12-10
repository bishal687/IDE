"""Data models for the automation engine."""
from __future__ import annotations

import time
import uuid
from dataclasses import dataclass, field
from enum import Enum
from typing import Any


class TriggerType(str, Enum):
    MANUAL = "manual"
    PROJECT_OPENED = "project_opened"
    FILE_CHANGED = "file_changed"
    INTERVAL = "interval"
    ONCE = "once"


class ActionType(str, Enum):
    RUN_COMMAND = "run_command"
    RUN_TESTS = "run_tests"
    RUN_LINT = "run_lint"
    RUN_BUILD = "run_build"
    REFRESH_INDEX = "refresh_index"
    CREATE_CHECKPOINT = "create_checkpoint"
    RUN_AGENT_TASK = "run_agent_task"
    NOTIFY = "notify"
    GIT_STATUS = "git_status"


class RunStatus(str, Enum):
    PENDING = "pending"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"
    SKIPPED = "skipped"


@dataclass
class TriggerConfig:
    type: TriggerType = TriggerType.MANUAL
    interval_seconds: int = 0
    run_at: float = 0.0
    file_glob: str = ""
    debounce_seconds: int = 5
    enabled: bool = True

    def to_dict(self) -> dict[str, Any]:
        return {
            "type": self.type.value,
            "interval_seconds": self.interval_seconds,
            "run_at": self.run_at,
            "file_glob": self.file_glob,
            "debounce_seconds": self.debounce_seconds,
            "enabled": self.enabled,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any] | None) -> "TriggerConfig":
        data = data or {}
        raw_type = str(data.get("type", TriggerType.MANUAL.value))
        try:
            trigger_type = TriggerType(raw_type)
        except ValueError:
            trigger_type = TriggerType.MANUAL
        return cls(
            type=trigger_type,
            interval_seconds=max(0, int(data.get("interval_seconds", 0) or 0)),
            run_at=float(data.get("run_at", 0.0) or 0.0),
            file_glob=str(data.get("file_glob", "") or ""),
            debounce_seconds=max(1, int(data.get("debounce_seconds", 5) or 5)),
            enabled=bool(data.get("enabled", True)),
        )


@dataclass
class ActionConfig:
    type: ActionType = ActionType.RUN_COMMAND
    name: str = ""
    command: str = ""
    prompt: str = ""
    message: str = ""
    timeout_seconds: int = 120
    continue_on_error: bool = False
    enabled: bool = True

    def to_dict(self) -> dict[str, Any]:
        return {
            "type": self.type.value,
            "name": self.name,
            "command": self.command,
            "prompt": self.prompt,
            "message": self.message,
            "timeout_seconds": self.timeout_seconds,
            "continue_on_error": self.continue_on_error,
            "enabled": self.enabled,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any] | None) -> "ActionConfig":
        data = data or {}
        raw_type = str(data.get("type", ActionType.RUN_COMMAND.value))
        try:
            action_type = ActionType(raw_type)
        except ValueError:
            action_type = ActionType.RUN_COMMAND
        return cls(
            type=action_type,
            name=str(data.get("name", "") or ""),
            command=str(data.get("command", "") or ""),
            prompt=str(data.get("prompt", "") or ""),
            message=str(data.get("message", "") or ""),
            timeout_seconds=max(1, int(data.get("timeout_seconds", 120) or 120)),
            continue_on_error=bool(data.get("continue_on_error", False)),
            enabled=bool(data.get("enabled", True)),
        )


@dataclass
class Workflow:
    id: str = field(default_factory=lambda: uuid.uuid4().hex[:12])
    name: str = "New workflow"
    description: str = ""
    enabled: bool = True
    trigger: TriggerConfig = field(default_factory=TriggerConfig)
    actions: list[ActionConfig] = field(default_factory=list)
    project_root: str = ""
    created_at: float = field(default_factory=time.time)
    updated_at: float = field(default_factory=time.time)
    last_run_at: float = 0.0
    next_run_at: float = 0.0

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "name": self.name,
            "description": self.description,
            "enabled": self.enabled,
            "trigger": self.trigger.to_dict(),
            "actions": [a.to_dict() for a in self.actions],
            "project_root": self.project_root,
            "created_at": self.created_at,
            "updated_at": self.updated_at,
            "last_run_at": self.last_run_at,
            "next_run_at": self.next_run_at,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "Workflow":
        return cls(
            id=str(data.get("id") or uuid.uuid4().hex[:12]),
            name=str(data.get("name", "New workflow") or "New workflow"),
            description=str(data.get("description", "") or ""),
            enabled=bool(data.get("enabled", True)),
            trigger=TriggerConfig.from_dict(data.get("trigger")),
            actions=[ActionConfig.from_dict(a) for a in (data.get("actions") or [])],
            project_root=str(data.get("project_root", "") or ""),
            created_at=float(data.get("created_at", time.time()) or time.time()),
            updated_at=float(data.get("updated_at", time.time()) or time.time()),
            last_run_at=float(data.get("last_run_at", 0.0) or 0.0),
            next_run_at=float(data.get("next_run_at", 0.0) or 0.0),
        )


@dataclass
class StepResult:
    action_type: str
    name: str
    status: RunStatus
    started_at: float = 0.0
    finished_at: float = 0.0
    output: str = ""
    error: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "action_type": self.action_type,
            "name": self.name,
            "status": self.status.value,
            "started_at": self.started_at,
            "finished_at": self.finished_at,
            "output": self.output,
            "error": self.error,
        }


@dataclass
class AutomationRun:
    id: str = field(default_factory=lambda: uuid.uuid4().hex[:12])
    workflow_id: str = ""
    workflow_name: str = ""
    trigger_type: str = TriggerType.MANUAL.value
    status: RunStatus = RunStatus.PENDING
    started_at: float = field(default_factory=time.time)
    finished_at: float = 0.0
    summary: str = ""
    error: str = ""
    steps: list[StepResult] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "workflow_id": self.workflow_id,
            "workflow_name": self.workflow_name,
            "trigger_type": self.trigger_type,
            "status": self.status.value,
            "started_at": self.started_at,
            "finished_at": self.finished_at,
            "summary": self.summary,
            "error": self.error,
            "steps": [s.to_dict() for s in self.steps],
        }
