"""Tests for local automation engine."""
from __future__ import annotations

import sys
from pathlib import Path

from aura.automation.engine import AutomationEngine
from aura.automation.models import ActionConfig, ActionType, TriggerConfig, TriggerType, Workflow


class _Events:
    def __init__(self):
        self.messages = []

    def emit(self, message, channel):
        self.messages.append((channel, message))


class _Output:
    def emit(self, message, channel):
        pass


class _State:
    def __init__(self, root: Path):
        self.workspace = type("W", (), {"root": root})()
        self.events = type("E", (), {"output_message": _Output()})()
        self.agent_runtime = type("R", (), {"checkpoint_manager": None})()

    def refresh_project_memory(self):
        return 3


def test_automation_persists_and_runs_command(tmp_path: Path) -> None:
    state = _State(tmp_path)
    engine = AutomationEngine(
        state=state,
        workflows_path=tmp_path / "workflows.json",
        history_path=tmp_path / "runs.json",
    )
    wf = Workflow(
        name="Echo",
        project_root=str(tmp_path),
        trigger=TriggerConfig(type=TriggerType.MANUAL),
        actions=[ActionConfig(type=ActionType.RUN_COMMAND, command=f"{sys.executable} -c \"print('hello')\"")],
    )
    engine.upsert_workflow(wf)
    loaded = engine.list_workflows()
    assert any(w.name == "Echo" for w in loaded)

    run = engine.run_workflow(wf)
    assert run.status.value == "completed"
    assert run.steps[0].status.value == "completed"
    assert "hello" in run.steps[0].output.lower()

    runs = engine.list_runs()
    assert runs and runs[0].workflow_name == "Echo"


def test_automation_due_interval(tmp_path: Path) -> None:
    state = _State(tmp_path)
    engine = AutomationEngine(
        state=state,
        workflows_path=tmp_path / "workflows.json",
        history_path=tmp_path / "runs.json",
        now=lambda: 1000.0,
    )
    wf = Workflow(
        name="Scheduled",
        enabled=True,
        trigger=TriggerConfig(type=TriggerType.INTERVAL, interval_seconds=60),
        actions=[ActionConfig(type=ActionType.NOTIFY, message="hi")],
        last_run_at=900.0,
    )
    engine.save_workflows([wf])
    due = engine.due_workflows(moment=961.0)
    assert len(due) == 1
    assert due[0].name == "Scheduled"


def test_automation_refuses_denied_command(tmp_path: Path) -> None:
    state = _State(tmp_path)
    engine = AutomationEngine(
        state=state,
        workflows_path=tmp_path / "workflows.json",
        history_path=tmp_path / "runs.json",
    )
    wf = Workflow(
        name="Danger",
        project_root=str(tmp_path),
        trigger=TriggerConfig(type=TriggerType.MANUAL),
        actions=[ActionConfig(type=ActionType.RUN_COMMAND, command="rm -rf /")],
    )
    run = engine.run_workflow(wf)

    assert run.status.value == "failed"
    assert "blocked by policy" in (run.steps[0].error or "").lower()


def test_automation_command_runs_without_a_shell(tmp_path: Path) -> None:
    state = _State(tmp_path)
    engine = AutomationEngine(
        state=state,
        workflows_path=tmp_path / "workflows.json",
        history_path=tmp_path / "runs.json",
    )
    wf = Workflow(
        name="Echo",
        project_root=str(tmp_path),
        trigger=TriggerConfig(type=TriggerType.MANUAL),
        actions=[
            ActionConfig(type=ActionType.RUN_COMMAND, command=f"{sys.executable} -c \"print('hello')\"")
        ],
    )
    run = engine.run_workflow(wf)

    assert run.status.value == "completed"
    assert "hello" in run.steps[0].output.lower()
