# AURA IDE — System Architecture

## 1. Objective

AURA IDE is a local-first, Windows 11 desktop coding environment with an integrated autonomous AI agent. The system is designed for Snapdragon ARM64 hardware with 16 GB shared RAM and Qualcomm Adreno graphics. Core functionality must run without paid AI APIs.

## 2. Design Principles

- **Local-first**: All essential IDE and agent capabilities work offline with local models.
- **Modular boundaries**: UI, agent engine, tool runtime, AI runtime, storage, and integrations are independent packages with explicit interfaces.
- **Memory discipline**: One large local model loaded at a time; aggressive context budgeting; lazy loading for heavy subsystems.
- **Safe autonomy**: Agent actions are permissioned, auditable, diff-reviewed, and reversible through Git checkpoints.
- **Incremental delivery**: Each major module is testable in isolation before integration.
- **ARM64 compatibility**: Dependencies and packaging must support Windows ARM64 or provide viable ARM64-compatible alternatives.

## 3. High-Level Component Map

```text
+----------------------------------------------------------------------------------+
|                                   PySide6 UI                                     |
|  MainWindow | Editor | Explorer | Terminal | Chat | Problems | Git | Settings    |
+-----------------------------------------+----------------------------------------+
                                          |
                                          v
+----------------------------------------------------------------------------------+
|                              Application Core / Services                         |
|  AppState | CommandBus | EventBus | TaskScheduler | Config | WorkspaceManager    |
+-------------------+---------------------------+---------------------------+------+
                    |                           |                           |
                    v                           v                           v
+---------------------------+   +-------------------------------+   +-------------+
|        Agent Engine       |   |        AI Runtime Layer       |   |   Storage   |
| Planner/Orchestrator      |   | ModelManager                  |   | SQLite      |
| Role Agents               |   | Provider adapters             |   | Sessions    |
| Context Manager           |   | llama.cpp / Ollama            |   | Tasks       |
| Tool Dispatcher           |   | Streaming / token accounting  |   | Checkpoints |
+-------------+-------------+   +-------------------------------+   +-------------+
              |
              v
+----------------------------------------------------------------------------------+
|                                Tool Runtime / Integrations                        |
| File tools | Search | Patch | Shell | Tests | Git | MCP | Tree-sitter index       |
+----------------------------------------------------------------------------------+
              |
              v
+----------------------------------------------------------------------------------+
|                              Workspace / OS / External Processes                  |
| Project files | Git repo | Local model server | Test runners | MCP servers        |
+----------------------------------------------------------------------------------+
```

## 4. Module Responsibilities

### 4.1 `aura.ui`
Responsible for presentation and user interaction only. No direct file mutation or model execution logic.

- **MainWindow**: Dock layout, menus, status bar, command palette hooks.
- **ProjectExplorer**: Workspace tree, file operations UI, ignore rules display.
- **Editor**: Multi-tab QScintilla editor, syntax highlighting, diagnostics markers, diff preview.
- **TerminalPanel**: Embedded terminal/process output using `QProcess` or PTY abstraction.
- **ChatPanel**: Streaming chat, task timeline, tool approvals, agent status.
- **Problems/Output**: Diagnostics, lint/test output, agent logs.
- **SettingsDialog**: Model/provider selection, context length, permissions, paths.

### 4.2 `aura.core`
Application orchestration and shared contracts.

- **WorkspaceManager**: Open/close workspace, enforce workspace boundary, recent projects.
- **ConfigService**: Load/save config, schema validation via Pydantic, defaults.
- **EventBus**: Qt signals or internal pub/sub for UI updates and background events.
- **CommandBus**: User/agent commands mapped to handlers.
- **TaskScheduler**: Background jobs on `QThreadPool`/worker threads; cancellation tokens.

### 4.3 `aura.ai`
Local inference abstraction. The rest of the system depends on interfaces, not provider specifics.

- **ModelRegistry**: Installed models, metadata, quantization, context limit, RAM estimate.
- **ModelManager**: Load/unload/select active model; ensures single large model residency.
- **ProviderAdapter interface**: `generate`, `stream_generate`, `embed` (optional), `health`.
- **LlamaCppAdapter**: Talks to local llama.cpp server or embedded binding/process.
- **OllamaAdapter**: Optional provider through local Ollama HTTP API.
- **PromptBuilder**: Role/system prompts, tool schemas, context packing.
- **TokenBudgeter**: Estimates tokens, truncates/summarizes context, enforces limits.

### 4.4 `aura.agent`
Autonomous coding engine. Runs as a state machine, not ad-hoc prompt calls.

- **AgentOrchestrator**: Receives user goal, creates task plan, dispatches role agents.
- **RoleAgents**: Architect, Planner, Developer, Debugger, Testing, Reviewer, Research. Roles are prompt/policy profiles executed through the same engine.
- **ContextManager**: Collects relevant files, symbols, errors, git state, and conversation history.
- **ToolDispatcher**: Validates tool calls, checks permissions, executes tools, records results.
- **ExecutionLoop**: Plan -> act -> observe -> reflect -> continue/stop.
- **SessionManager**: Persists task state, messages, tool calls, checkpoints.

### 4.5 `aura.tools`
Controlled capabilities exposed to the agent and selected UI actions.

- File system tools: `list_files`, `read_file`, `write_file`, `apply_patch`, `create_directory`, `delete_file`.
- Code intelligence: `search_code`, Tree-sitter symbol lookup.
- Execution: `run_command`, `run_tests`.
- Git: `git_status`, `git_diff`, future checkpoint/commit helpers.
- MCP bridge: discover and call approved MCP tools.

### 4.6 `aura.index`
Project understanding and retrieval.

- **FileIndex**: File metadata, hashes, ignore rules, incremental updates.
- **SymbolIndex**: Tree-sitter parsing for definitions/references where supported.
- **SearchIndex**: Fast text search; SQLite FTS5 or ripgrep-backed search with cached results.
- **ContextRetriever**: Selects minimal relevant context for agent prompts.

### 4.7 `aura.storage`
SQLite-backed persistence.

- Sessions, messages, tool calls, task plans.
- Model configuration and permissions.
- Project metadata and recent workspaces.
- Audit log for destructive/privileged operations.

### 4.8 `aura.integrations`
- **GitIntegration**: status/diff/checkpoint/rollback; uses Git CLI via controlled subprocess.
- **MCPIntegration**: MCP client, server registry, capability discovery, permission mapping.
- **TerminalIntegration**: shell execution, environment capture, output streaming.

## 5. Execution Flows

### 5.1 Application Startup

1. Load config and validate schema.
2. Initialize logging, SQLite, and workspace state.
3. Start UI shell with lazy panel creation.
4. Probe local AI providers in background (llama.cpp/Ollama availability).
5. Load last workspace metadata, not full file contents.
6. Start file watcher/indexer incrementally.

### 5.2 User Chat / Agent Task Flow

```text
User request
  -> ChatPanel emits TaskRequest
  -> AgentOrchestrator creates Session + TaskPlan
  -> ContextManager builds bounded context
  -> Active RoleAgent generates next action via AI Runtime
  -> Response parsed as:
       - assistant message
       - structured tool call(s)
       - plan update / final result
  -> ToolDispatcher validates + permission gate
  -> Tool executes in workspace sandbox
  -> Observation recorded in SQLite and fed back to agent
  -> Loop continues until complete, blocked, or user stop
  -> UI receives streaming updates/events
```

### 5.3 Tool Execution Flow

1. Agent emits structured tool call (Pydantic model).
2. Dispatcher validates schema and workspace path.
3. Permission policy evaluated: allow, ask user, or deny.
4. Destructive/shell actions create audit record; file edits can create Git checkpoint.
5. Tool runs with timeout, output size cap, and cancellation support.
6. Result normalized to `ToolResult` with status, stdout/stderr, artifacts, and errors.
7. Result persisted and returned to agent context.

### 5.4 File Edit Flow

1. Agent reads target file(s) and relevant context.
2. Agent proposes patch/diff, not blind overwrite, for existing files.
3. UI shows diff preview for user approval when policy requires.
4. `apply_patch` validates target path, patch format, and expected file hash.
5. Optional Git checkpoint created before write.
6. File written atomically (temp file + replace).
7. Index invalidated for changed files; diagnostics refreshed.

## 6. Agent Architecture

### 6.1 Single-Model, Multi-Role Strategy

To conserve memory, specialized agents are role profiles over one loaded local model. Role switching changes:

- System prompt and responsibilities.
- Allowed tools.
- Output schema.
- Context selection strategy.
- Stop/approval policy.

No concurrent large-model loads. If a secondary embedding/small utility model is used later, it must be explicitly budgeted and optional.

### 6.2 Role Responsibilities

| Role | Primary Responsibility | Typical Tools | Output |
|------|------------------------|---------------|--------|
| Architect | System design, boundaries, tradeoffs | read/list/search/git | Architecture notes, decisions |
| Planner | Break goal into actionable steps | read/list/search | Task plan with acceptance criteria |
| Developer | Implement code changes | read/write/patch/search | Code edits, patch summary |
| Debugger | Diagnose failures | read/search/run/tests/git_diff | Root cause, fix plan |
| Testing | Create/run tests, verify behavior | read/write/run_tests | Test results, coverage gaps |
| Reviewer | Inspect correctness/security/style | read/search/git_diff | Review findings, risk assessment |
| Research | Gather local docs/code/MCP facts | search/read/MCP | Evidence-based notes |

### 6.3 Agent State Machine

```text
IDLE -> PLANNING -> CONTEXT_GATHERING -> ACTING -> OBSERVING -> REFLECTING
  ^                                                    |             |
  |                                                    v             v
  +--------------------------- COMPLETE <---------------+-------------+
  |                                                    |
  +--------------------------- BLOCKED/WAITING_APPROVAL+
  +--------------------------- FAILED/CANCELLED
```

State transitions are persisted to SQLite for session recovery.

## 7. Data Contracts

All agent-tool and provider boundaries use Pydantic models.

```python
class ToolCall(BaseModel):
    id: str
    name: str
    arguments: dict
    requested_by: str  # role/session

class ToolResult(BaseModel):
    call_id: str
    ok: bool
    output: str
    error: str | None = None
    artifacts: list[str] = []
    duration_ms: int

class AgentMessage(BaseModel):
    session_id: str
    role: str
    content: str
    tool_calls: list[ToolCall] = []
    status: str
```

Structured tool calling is preferred. If a model lacks native tool calling, the adapter uses a strict JSON schema prompt and validates/repairs output before execution.

## 8. Memory and Performance Constraints

Target: 16 GB RAM total, shared with OS and Adreno GPU.

### 8.1 Budget Targets

| Component | Target Budget | Notes |
|-----------|---------------:|------|
| OS + background | 3.0 - 4.5 GB | Reserve; outside app control |
| AURA UI/editor/index | 0.8 - 1.5 GB | Depends on project size/open tabs |
| SQLite/index caches | 0.2 - 0.5 GB | Bounded caches |
| Agent/runtime overhead | 0.3 - 0.7 GB | Prompts, queues, logs |
| Local model runtime | 4.0 - 7.0 GB | Primary consumer; quantized models |

These are planning budgets, not hard guarantees. The app must expose memory telemetry and degrade gracefully.

### 8.2 Memory Controls

- Default to small/medium quantized GGUF models suitable for 16 GB shared systems.
- Load one model at a time; explicit unload before switching.
- Configure context length conservatively; expose slider with RAM warning.
- Stream tokens to UI; do not buffer full responses unnecessarily.
- Cap tool output captured into prompts.
- Summarize old conversation turns and store full history in SQLite.
- Use incremental Tree-sitter parsing and LRU caches for file/index data.

## 9. Security Architecture

- **Workspace sandbox**: All file tools resolve paths and reject escapes outside selected workspace.
- **Command approval**: Shell commands require user approval by default; allowlist for safe read-only commands can be configured.
- **Destructive action gate**: `delete_file`, mass overwrite, package install, and Git reset-like operations require explicit confirmation.
- **Diff-first edits**: Existing file modifications show diff before apply unless user explicitly enables trusted auto-apply.
- **Audit log**: Every tool call, approval decision, and command result recorded.
- **Process isolation**: Run tests/commands as subprocesses with timeout, cwd bound to workspace, and limited environment.
- **No untrusted execution**: Generated code is never auto-executed beyond approved test/command flows.

## 10. Observability and Recovery

- Structured logs with session/task/tool correlation IDs.
- Agent timeline in UI: plan steps, tool calls, approvals, errors.
- SQLite-persisted sessions allow resume after crash.
- Git checkpoints before risky multi-file edits; rollback command exposed in UI.
- Crash-safe writes for config and session state.

## 11. Testing Strategy

- **Unit tests**: Pydantic schemas, path sandbox, patch application, config, token budgeting.
- **Integration tests**: tool dispatcher permissions, agent loop with mock LLM, SQLite persistence, Git operations in temp repos.
- **UI smoke tests**: pytest-qt for critical workflows (open workspace, edit, chat, approval dialog).
- **End-to-end local tests**: small fixture repo + mock/local tiny model for agent task completion.
- **Performance tests**: startup time, index refresh, memory ceiling checks, model load/unload.
- **Security tests**: path traversal, command injection inputs, disallowed tool calls, approval bypass attempts.

## 12. Local Run and Packaging (out of scope)

AURA IDE is a personal, local-only desktop app. It is not deployed or hosted.

- Run from the checkout: `python -m aura`, or `python scripts/dev.py` for restart-on-save.
- Install in editable mode: `python -m pip install -e .[dev]`.
- Bundle the app, not models. Models stay in the user's own model server (Ollama/llama.cpp).
- Store user data in `%APPDATA%/AURA_IDE` by default, or inside the repo via
  `AURA_CONFIG_DIR` / `AURA_DATA_DIR`.
- Installer and release pipelines are not part of this project.

## 13. Open Risks

- **ARM64 wheel availability** for PySide6/QScintilla/Tree-sitter bindings must be validated early.
- **Local model quality** on constrained hardware may require smaller models and tighter prompts.
- **Terminal embedding** on Windows can be complex; fallback to process-output panel if PTY is unstable.
- **MCP ecosystem variance**: capability and security models differ by server; treat as optional and permissioned.