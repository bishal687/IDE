"""Core automation engine: persistence, execution, and schedule checks."""
from __future__ import annotations

import asyncio
import concurrent.futures
import json
import os
import shlex
import subprocess
import sys
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

from aura.automation.models import (
    ActionConfig,
    ActionType,
    AutomationRun,
    RunStatus,
    StepResult,
    TriggerConfig,
    TriggerType,
    Workflow,
)
from aura.core.config import data_dir
from aura.core.permissions import check_command_policy
from aura.integrations.git import GitAdapter


class AutomationEngine:
    """Executes and persists local automation workflows."""

    def __init__(
        self,
        *,
        state: Any,
        workflows_path: Path | None = None,
        history_path: Path | None = None,
        now: Callable[[], float] | None = None,
    ) -> None:
        self.state = state
        base = data_dir()
        self.workflows_path = workflows_path or (base / "automations.json")
        self.history_path = history_path or (base / "automation_runs.json")
        self._now = now or time.time
        self._running = False
        self._cancel_requested = False

    def _timestamp(self) -> float:
        return float(self._now())

    @property
    def is_running(self) -> bool:
        return self._running

    def cancel(self) -> None:
        self._cancel_requested = True

    # -- persistence -----------------------------------------------------
    def list_workflows(self) -> list[Workflow]:
        if not self.workflows_path.exists():
            return self._default_workflows()
        try:
            raw = json.loads(self.workflows_path.read_text(encoding="utf-8"))
        except Exception:
            return self._default_workflows()
        items = raw if isinstance(raw, list) else raw.get("workflows", [])
        workflows = [Workflow.from_dict(item) for item in items if isinstance(item, dict)]
        return workflows or self._default_workflows()

    def save_workflows(self, workflows: list[Workflow]) -> None:
        self.workflows_path.parent.mkdir(parents=True, exist_ok=True)
        payload = [workflow.to_dict() for workflow in workflows]
        self.workflows_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")

    def upsert_workflow(self, workflow: Workflow) -> list[Workflow]:
        workflows = self.list_workflows()
        workflow.updated_at = self._timestamp()
        replaced = False
        for index, existing in enumerate(workflows):
            if existing.id == workflow.id:
                workflows[index] = workflow
                replaced = True
                break
        if not replaced:
            workflows.insert(0, workflow)
        self.save_workflows(workflows)
        return workflows

    def delete_workflow(self, workflow_id: str) -> list[Workflow]:
        workflows = [w for w in self.list_workflows() if w.id != workflow_id]
        self.save_workflows(workflows)
        return workflows

    def set_enabled(self, workflow_id: str, enabled: bool) -> list[Workflow]:
        workflows = self.list_workflows()
        for workflow in workflows:
            if workflow.id == workflow_id:
                workflow.enabled = enabled
                workflow.updated_at = self._timestamp()
                break
        self.save_workflows(workflows)
        return workflows

    def list_runs(self, limit: int = 50) -> list[AutomationRun]:
        if not self.history_path.exists():
            return []
        try:
            raw = json.loads(self.history_path.read_text(encoding="utf-8"))
        except Exception:
            return []
        items = raw if isinstance(raw, list) else raw.get("runs", [])
        runs: list[AutomationRun] = []
        for item in items[:limit]:
            if not isinstance(item, dict):
                continue
            runs.append(
                AutomationRun(
                    id=str(item.get("id", "")),
                    workflow_id=str(item.get("workflow_id", "")),
                    workflow_name=str(item.get("workflow_name", "")),
                    trigger_type=str(item.get("trigger_type", TriggerType.MANUAL.value)),
                    status=RunStatus(str(item.get("status", RunStatus.COMPLETED.value))),
                    started_at=float(item.get("started_at", 0.0) or 0.0),
                    finished_at=float(item.get("finished_at", 0.0) or 0.0),
                    summary=str(item.get("summary", "") or ""),
                    error=str(item.get("error", "") or ""),
                    steps=[
                        StepResult(
                            action_type=str(s.get("action_type", "")),
                            name=str(s.get("name", "")),
                            status=RunStatus(str(s.get("status", RunStatus.COMPLETED.value))),
                            started_at=float(s.get("started_at", 0.0) or 0.0),
                            finished_at=float(s.get("finished_at", 0.0) or 0.0),
                            output=str(s.get("output", "") or ""),
                            error=str(s.get("error", "") or ""),
                        )
                        for s in (item.get("steps") or [])
                        if isinstance(s, dict)
                    ],
                )
            )
        return runs

    def _save_run(self, run: AutomationRun) -> None:
        runs = [run.to_dict()] + [r.to_dict() for r in self.list_runs(limit=200)]
        self.history_path.parent.mkdir(parents=True, exist_ok=True)
        self.history_path.write_text(json.dumps(runs[:200], indent=2), encoding="utf-8")

    # -- defaults --------------------------------------------------------
    def _default_workflows(self) -> list[Workflow]:
        root = str(self.state.workspace.root) if self.state.workspace.root else ""
        return [
            Workflow(
                name="Project Health Check",
                description="Run lightweight local checks for the active project.",
                enabled=False,
                trigger=TriggerConfig(type=TriggerType.MANUAL),
                project_root=root,
                actions=[
                    ActionConfig(type=ActionType.REFRESH_INDEX, name="Refresh project index"),
                    ActionConfig(type=ActionType.GIT_STATUS, name="Check Git status"),
                ],
            ),
            Workflow(
                name="Lint + Tests",
                description="Run lint and tests using project scripts when available.",
                enabled=False,
                trigger=TriggerConfig(type=TriggerType.MANUAL),
                project_root=root,
                actions=[
                    ActionConfig(type=ActionType.RUN_LINT, name="Run lint"),
                    ActionConfig(type=ActionType.RUN_TESTS, name="Run tests"),
                ],
            ),
        ]

    # -- schedule helpers ------------------------------------------------
    def due_workflows(self, *, moment: float | None = None) -> list[Workflow]:
        now = self._timestamp() if moment is None else float(moment)
        due: list[Workflow] = []
        for workflow in self.list_workflows():
            if not workflow.enabled or not workflow.trigger.enabled:
                continue
            if workflow.trigger.type == TriggerType.INTERVAL:
                interval = max(30, workflow.trigger.interval_seconds)
                next_run = workflow.next_run_at or (workflow.last_run_at + interval)
                if next_run and next_run <= now:
                    due.append(workflow)
            elif workflow.trigger.type == TriggerType.ONCE:
                if workflow.trigger.run_at and workflow.trigger.run_at <= now and not workflow.last_run_at:
                    due.append(workflow)
        return due

    def mark_scheduled(self, workflow: Workflow, *, ran_at: float | None = None) -> Workflow:
        now = self._timestamp() if ran_at is None else float(ran_at)
        workflow.last_run_at = now
        if workflow.trigger.type == TriggerType.INTERVAL:
            workflow.next_run_at = now + max(30, workflow.trigger.interval_seconds)
        elif workflow.trigger.type == TriggerType.ONCE:
            workflow.enabled = False
            workflow.next_run_at = 0.0
        workflow.updated_at = now
        return workflow

    # -- execution -------------------------------------------------------
    def run_workflow(
        self,
        workflow: Workflow,
        *,
        trigger_type: TriggerType | None = None,
        on_event: Callable[[str, dict[str, Any]], None] | None = None,
    ) -> AutomationRun:
        self._running = True
        self._cancel_requested = False
        run = AutomationRun(
            workflow_id=workflow.id,
            workflow_name=workflow.name,
            trigger_type=(trigger_type or workflow.trigger.type).value,
            status=RunStatus.RUNNING,
            started_at=self._timestamp(),
        )

        def emit(event: str, payload: dict[str, Any]) -> None:
            if on_event is not None:
                on_event(event, payload)

        emit("run_started", {"workflow": workflow.name, "run_id": run.id})
        try:
            for action in workflow.actions:
                if self._cancel_requested:
                    run.status = RunStatus.CANCELLED
                    run.error = "Cancelled by user."
                    break
                if not action.enabled:
                    continue
                step = StepResult(
                    action_type=action.type.value,
                    name=action.name or action.type.value,
                    status=RunStatus.RUNNING,
                    started_at=self._timestamp(),
                )
                emit("step_started", {"name": step.name, "type": step.action_type})
                try:
                    output = self._execute_action(action)
                    step.status = RunStatus.COMPLETED
                    step.output = output
                except Exception as exc:
                    step.status = RunStatus.FAILED
                    step.error = f"{type(exc).__name__}: {exc}"
                step.finished_at = self._timestamp()
                run.steps.append(step)
                emit(
                    "step_finished",
                    {
                        "name": step.name,
                        "status": step.status.value,
                        "output": step.output,
                        "error": step.error,
                    },
                )
                if step.status == RunStatus.FAILED and not action.continue_on_error:
                    run.status = RunStatus.FAILED
                    run.error = step.error
                    break

            if run.status == RunStatus.RUNNING:
                failed = [s for s in run.steps if s.status == RunStatus.FAILED]
                run.status = RunStatus.FAILED if failed else RunStatus.COMPLETED
            run.finished_at = self._timestamp()
            run.summary = self._summarize_run(run)
            emit("run_finished", {"status": run.status.value, "summary": run.summary})
            return run
        finally:
            self._running = False
            self._save_run(run)
            self._persist_workflow_run_state(workflow)

    def _persist_workflow_run_state(self, workflow: Workflow) -> None:
        workflows = self.list_workflows()
        for index, existing in enumerate(workflows):
            if existing.id == workflow.id:
                existing.last_run_at = workflow.last_run_at
                existing.next_run_at = workflow.next_run_at
                existing.enabled = workflow.enabled
                existing.updated_at = workflow.updated_at
                workflows[index] = existing
                self.save_workflows(workflows)
                return

    def _summarize_run(self, run: AutomationRun) -> str:
        completed = len([s for s in run.steps if s.status == RunStatus.COMPLETED])
        failed = len([s for s in run.steps if s.status == RunStatus.FAILED])
        return f"{run.status.value}: {completed} step(s) completed, {failed} failed"

    # -- actions ---------------------------------------------------------
    def _execute_action(self, action: ActionConfig) -> str:
        if action.type == ActionType.RUN_COMMAND:
            return self._run_command(action.command, timeout=action.timeout_seconds)
        if action.type == ActionType.RUN_TESTS:
            return self._run_project_command(("test", "tests", "check"))
        if action.type == ActionType.RUN_LINT:
            return self._run_project_command(("lint", "check"))
        if action.type == ActionType.RUN_BUILD:
            return self._run_project_command(("build", "compile"))
        if action.type == ActionType.REFRESH_INDEX:
            count = self.state.refresh_project_memory()
            return f"Project index refreshed: {count} facts"
        if action.type == ActionType.CREATE_CHECKPOINT:
            return self._create_checkpoint(action.name or "Automation checkpoint")
        if action.type == ActionType.RUN_AGENT_TASK:
            return self._run_agent_task(action.prompt, timeout=action.timeout_seconds)
        if action.type == ActionType.NOTIFY:
            message = action.message or action.prompt or "Automation notification"
            self.state.events.output_message.emit(message, "Automation")
            return message
        if action.type == ActionType.GIT_STATUS:
            return self._git_status()
        raise ValueError(f"Unsupported action type: {action.type}")

    def _run_project_command(self, script_keys: tuple[str, ...]) -> str:
        root = self.state.workspace.root
        if root is None:
            raise RuntimeError("No workspace is open.")
        command = self._detect_project_command(Path(root), script_keys)
        if not command:
            raise RuntimeError(
                f"No configured project command found for: {', '.join(script_keys)}"
            )
        return self._run_command(command, timeout=120)

    def _detect_project_command(self, root: Path, script_keys: tuple[str, ...]) -> str:
        package = root / "package.json"
        if package.exists():
            try:
                data = json.loads(package.read_text(encoding="utf-8"))
                scripts = (data.get("scripts") or {}) if isinstance(data, dict) else {}
                for key in script_keys:
                    if key in scripts:
                        return f"npm run {key}"
            except Exception:
                pass
        pyproject = root / "pyproject.toml"
        if pyproject.exists():
            text = pyproject.read_text(encoding="utf-8", errors="replace").lower()
            if "pytest" in text and ("test" in script_keys or "tests" in script_keys):
                return f"{sys.executable} -m pytest"
            if "ruff" in text and "lint" in script_keys:
                return f"{sys.executable} -m ruff check ."
        makefile = root / "Makefile"
        if makefile.exists():
            text = makefile.read_text(encoding="utf-8", errors="replace")
            for key in script_keys:
                if f"{key}:" in text:
                    return f"make {key}"
        return ""

    def _run_command(self, command: str, *, timeout: int) -> str:
        if not command.strip():
            raise ValueError("Command is empty.")
        mode, deny_patterns = self._permission_context()
        decision, reason = check_command_policy(mode, command, deny_patterns)
        if decision == "deny":
            raise RuntimeError(f"Command blocked by policy: {reason}")
        root = self.state.workspace.root
        cwd = str(root) if root else None
        argv = self._split_command(command)
        if argv:
            completed = subprocess.run(
                argv,
                cwd=cwd,
                shell=False,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=max(1, timeout),
            )
        else:
            completed = subprocess.run(
                command,
                cwd=cwd,
                shell=True,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=max(1, timeout),
            )
        output = (completed.stdout or "") + (("\n" + completed.stderr) if completed.stderr else "")
        output = output.strip() or "(no output)"
        if completed.returncode != 0:
            raise RuntimeError(f"Command failed ({completed.returncode}): {output[:4000]}")
        return output[:4000]

    def _permission_context(self) -> tuple[str, list[str]]:
        """Permission mode and deny patterns configured for the app."""
        config = getattr(getattr(self.state, "config_service", None), "config", None)
        approval = getattr(config, "approval", None)
        mode = str(getattr(approval, "mode", "") or "trusted")
        patterns = [str(p) for p in (getattr(approval, "deny_patterns", None) or [])]
        return mode, patterns

    @staticmethod
    def _split_command(command: str) -> list[str]:
        """Split a command into an argument vector so no shell is needed.

        Commands that rely on shell features (pipes, redirection, globs, ...)
        are left to the shell.
        """
        if any(ch in command for ch in "|&;<>$`*?~\n"):
            return []
        try:
            argv = shlex.split(command, posix=os.name != "nt")
        except ValueError:
            return []
        return argv if argv else []

    def _git_status(self) -> str:
        root = self.state.workspace.root
        if root is None:
            raise RuntimeError("No workspace is open.")
        adapter = GitAdapter(root)
        status = adapter.status()
        if not status.entries:
            return f"Git clean on {status.branch or 'current branch'}"
        lines = [f"{entry.index_status}{entry.worktree_status} {entry.path}" for entry in status.entries[:50]]
        return f"Branch: {status.branch}\n" + "\n".join(lines)

    def _create_checkpoint(self, label: str) -> str:
        root = self.state.workspace.root
        if root is None:
            raise RuntimeError("No workspace is open.")
        manager = self.state.agent_runtime.checkpoint_manager
        files = [p for p in Path(root).rglob("*") if p.is_file() and ".git" not in p.parts][:100]
        checkpoint_id = manager.create(label=label, project_root=Path(root), files=files)
        return f"Checkpoint created: {checkpoint_id}"

    def _run_agent_task(self, prompt: str, *, timeout: int) -> str:
        if not prompt.strip():
            raise ValueError("Agent task prompt is empty.")
        runtime = self.state.agent_runtime
        session = runtime.create_session()

        async def _run() -> str:
            return await asyncio.wait_for(
                runtime.run(session.id, prompt),
                timeout=max(10, timeout),
            )

        try:
            asyncio.get_running_loop()
        except RuntimeError:
            result = asyncio.run(_run())
        else:
            with concurrent.futures.ThreadPoolExecutor(max_workers=1) as pool:
                result = pool.submit(lambda: asyncio.run(_run())).result()
        text = str(result).strip()
        return text[:4000] if text else "Agent task completed."
