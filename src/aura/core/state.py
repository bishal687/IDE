"""Central application state container."""
from __future__ import annotations

from dataclasses import dataclass, field

from aura.agent.runtime import AgentRuntime
from aura.ai.model_manager import ModelManager
from aura.ai.usage_tracker import UsageTracker
from aura.core.config import ConfigService
from aura.core.events import EventBus
from aura.core.process_supervisor import ProcessSupervisor
from aura.core.project_index import ProjectMemoryService
from aura.core.workspace import WorkspaceManager
from aura.storage.db import Storage
from aura.tools.agent_tools import AgentTools


@dataclass
class AppState:
    config_service: ConfigService = field(default_factory=ConfigService)
    events: EventBus = field(default_factory=EventBus)
    workspace: WorkspaceManager = field(default_factory=WorkspaceManager)
    storage: Storage = field(default_factory=Storage)
    process_supervisor: ProcessSupervisor = field(default_factory=ProcessSupervisor)
    model_manager: ModelManager | None = None
    usage_tracker: UsageTracker | None = None
    agent_tools: AgentTools | None = None
    agent_runtime: AgentRuntime | None = None
    project_memory: ProjectMemoryService | None = None

    def initialize(self) -> None:
        cfg = self.config_service.load()
        self.model_manager = ModelManager(cfg)
        # Every model call in the app should go through the tracker so that token
        # usage and cost are accounted for. The runtime receives the tracker, not
        # the raw manager.
        self.usage_tracker = UsageTracker(
            self.model_manager,
            self.storage,
            budget_usd=cfg.ai.session_budget_usd,
        )
        self.agent_tools = AgentTools(self.workspace, self.process_supervisor)
        self.project_memory = ProjectMemoryService(self.storage)
        self.agent_runtime = AgentRuntime(
            self.usage_tracker,
            self.agent_tools,
            storage=self.storage,
            usage=self.usage_tracker,
            permission_mode=cfg.approval.mode,
            deny_patterns=cfg.approval.deny_patterns,
            memory_context=lambda: self.project_memory.context_for(
                self.workspace.root, limit=10
            ),
        )
        self._auto_configure_ollama(cfg)

    def _auto_configure_ollama(self, cfg) -> None:
        """Use an installed local Ollama model when config still points to a missing default."""
        if cfg.ai.provider != "ollama" or not self.model_manager:
            return
        if (cfg.ai.model_name or "").strip() not in ("", "qwen2.5-coder:3b"):
            return
        try:
            from aura.integrations.ollama_runtime import OllamaRuntimeManager

            mgr = OllamaRuntimeManager(base_url=cfg.ai.base_url or "http://127.0.0.1:11434")
            installed = mgr.list_models()
        except Exception:
            return
        names = [
            str(m.get("name") or m.get("model") or "")
            for m in installed
            if isinstance(m, dict) and (m.get("name") or m.get("model"))
        ]
        if not names:
            return
        suggested = self.model_manager.suggest_ollama_model(names)
        if not suggested:
            return
        cfg.ai.base_url = cfg.ai.base_url or "http://127.0.0.1:11434"
        cfg.ai.model_name = suggested
        cfg.ai.model_path = suggested
        self.config_service.save()

    def refresh_project_memory(self) -> int:
        """Scan the open project and store its facts. Returns the fact count."""
        if self.project_memory is None or self.workspace.root is None:
            return 0
        result = self.project_memory.refresh(self.workspace.root)
        return len(result.facts)
