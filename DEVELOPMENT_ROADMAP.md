# AURA IDE — Development Roadmap

## 1. Roadmap Goal

Deliver AURA IDE in incremental, testable milestones. Each phase produces a runnable artifact, has explicit acceptance criteria, and preserves previously working functionality.

## 2. Delivery Principles

- **Vertical slices over big-bang integration**: every phase ends with a usable capability.
- **Test gate per phase**: no phase is complete until its tests pass and known regressions are fixed.
- **Memory gate**: features affecting model/runtime must include memory observation on target-class constraints.
- **Security gate**: agent/tool features must include permission and sandbox checks before enablement.

## 3. Phase Overview

| Phase | Name | Primary Outcome | Est. Duration |
|------:|------|-----------------|---------------|
| 0 | Discovery & Foundations | Repo scaffold, tooling, CI, architecture baseline | 1 week |
| 1 | IDE Shell | PySide6 app, layout, settings, workspace model | 1-2 weeks |
| 2 | Editor & Project System | Explorer, tabs, QScintilla, search, file ops | 2 weeks |
| 3 | Terminal, Problems, Git Basics | Process execution, output panels, Git status/diff | 1-2 weeks |
| 4 | Local AI Runtime | Model adapters, streaming, memory telemetry | 2 weeks |
| 5 | Agent Core | Orchestrator, context, tool dispatcher, session persistence | 2 weeks |
| 6 | Agent Tools & Safe Execution | Full toolset, permissions, patch/diff, checkpoints | 1-2 weeks |
| 7 | Specialized Roles & Workflows | Architect/Planner/Developer/Debugger/Testing/Reviewer/Research | 2 weeks |
| 8 | Testing, Debugging, Hardening | E2E tests, error recovery, performance/security hardening | 2 weeks |
| 9 | MCP & Advanced Integrations | MCP client, extensibility, optional providers | 1-2 weeks |
| 10 | Local Verification & Hardening | Local run scripts, checks, docs, smoke test | 1 week |

Total planned range: ~16-20 weeks, depending on ARM64 dependency issues and model/runtime integration.

## 4. Detailed Phases

### Phase 0 — Discovery & Foundations

**Objectives**
- Confirm Python 3.11 + Windows ARM64 dependency availability.
- Create project scaffold, packaging metadata, lint/test config, and documentation skeleton.
- Establish coding standards and module boundaries.

**Deliverables**
- `pyproject.toml`, `src/` layout, `tests/` layout.
- `README.md`, architecture docs, contribution/dev setup notes.
- Base CI workflow for lint + unit tests.

**Key Tasks**
- Validate PySide6, QScintilla, tree-sitter, pydantic, pytest, sqlite availability on ARM64.
- Create logging/config bootstrap.
- Define Pydantic contracts for config, tool calls, tool results, agent messages.

**Acceptance Criteria**
- `python -m pytest` runs (even if only smoke tests).
- Lint/type checks run locally.
- App entrypoint launches a minimal window.

**Risks**
- Missing ARM64 wheels; mitigation: identify alternative packages or build strategy early.

---

### Phase 1 — IDE Shell

**Objectives**
- Build professional dark desktop shell with dockable panels.

**Deliverables**
- Main window, menu bar, status bar, dock layout.
- Settings dialog skeleton.
- Workspace open/close/recent projects.

**Key Tasks**
- Implement `MainWindow`, `AppState`, `WorkspaceManager`, `ConfigService`.
- Add theme system (QSS + palette).
- Persist window layout and recent workspaces.

**Tests**
- Config load/save/validation tests.
- pytest-qt smoke test for startup and workspace open.

**Acceptance Criteria**
- User can launch app, open folder, see layout, and reopen with persisted state.

---

### Phase 2 — Editor & Project System

**Objectives**
- Provide usable code editing experience.

**Deliverables**
- File explorer tree with create/rename/delete/request.
- Multi-tab QScintilla editor.
- Syntax highlighting, line numbers, basic autocomplete hooks.
- Project-wide search.

**Key Tasks**
- Implement file model with lazy directory loading.
- Integrate QScintilla lexers; fallback plain text editor if lexer unavailable.
- Add search service using ripgrep/subprocess or Python fallback with bounded results.
- Add file watcher/invalidation.

**Tests**
- File operation unit tests with workspace sandbox.
- Search correctness tests on fixture repo.
- UI tests for open/edit/save/close tab flows.

**Acceptance Criteria**
- User can browse, open, edit, save multiple files and search project.

---

### Phase 3 — Terminal, Problems, Git Basics

**Objectives**
- Add developer workflow panels.

**Deliverables**
- Integrated terminal/process panel.
- Problems/output panels.
- Git status/diff panel and refresh.

**Key Tasks**
- Implement `QProcess` command runner with streaming output and cancellation.
- Parse common diagnostics formats into Problems panel incrementally.
- Implement Git CLI adapter for `status`, `diff`, `log --oneline` (read-only initially).

**Tests**
- Command runner timeout/cancellation tests.
- Git adapter tests in temporary repositories.
- UI smoke tests for terminal output and git panel refresh.

**Acceptance Criteria**
- User can run commands, see output, and inspect Git status/diff inside IDE.

---

### Phase 4 — Local AI Runtime

**Objectives**
- Establish reliable local inference layer with memory-aware controls.

**Deliverables**
- Provider interface and adapters: llama.cpp server, optional Ollama.
- Model registry/config UI.
- Streaming chat backend (no agent autonomy yet).
- Memory/health status indicators.

**Key Tasks**
- Implement `ModelManager` single-load policy.
- Add llama.cpp HTTP client with streaming.
- Add Ollama adapter behind same interface.
- Add token/context budgeting and response truncation safeguards.
- Add model metadata: path/name, context, quantization, estimated RAM.

**Tests**
- Adapter contract tests with mocked HTTP server.
- Streaming parser tests.
- Model switch unload/load tests.
- Memory budget/config validation tests.

**Acceptance Criteria**
- User can select local model, send prompt, receive streaming response; no paid API required.

---

### Phase 5 — Agent Core

**Objectives**
- Build autonomous engine foundation.

**Deliverables**
- Agent orchestrator, execution loop, session persistence.
- Structured tool-call protocol.
- Chat timeline showing plan and agent state.

**Key Tasks**
- Implement state machine and task records in SQLite.
- Implement ContextManager with bounded file/snippet selection.
- Implement mock LLM-driven agent loop for deterministic tests.
- Add stop/cancel/resume session controls.

**Tests**
- State transition unit tests.
- Session persistence/recovery tests.
- Agent loop integration tests with scripted model responses.

**Acceptance Criteria**
- Agent can create plan, request context, and produce final response with persisted session.

---

### Phase 6 — Agent Tools & Safe Execution

**Objectives**
- Enable controlled autonomous actions.

**Deliverables**
- Full toolset: file, search, patch, command, tests, git status/diff, directory/delete.
- Permission/approval system.
- Diff preview and atomic patch application.
- Audit log and checkpoints.

**Key Tasks**
- Pydantic tool schemas and validators.
- Workspace path sandbox and symlink escape checks.
- Patch engine with precondition hash and conflict detection.
- Git checkpoint/rollback helpers.
- Approval UI for shell/destructive actions.

**Tests**
- Security tests: path traversal, command injection strings, workspace escape.
- Patch apply/reject tests.
- Approval gate integration tests.
- Audit log completeness tests.

**Acceptance Criteria**
- Agent can safely read/search/edit/run tests in workspace with user approvals and rollback support.

---

### Phase 7 — Specialized Roles & Workflows

**Objectives**
- Add role-based autonomy for software engineering tasks.

**Deliverables**
- Role profiles: Architect, Planner, Developer, Debugger, Testing, Reviewer, Research.
- Role-aware prompts, tool permissions, and output schemas.
- Task history and review UI.

**Key Tasks**
- Implement role registry and policy matrix.
- Implement sequential role handoff by orchestrator.
- Add code review/report generation.
- Add debugging workflow: reproduce -> diagnose -> patch -> test -> summarize.

**Tests**
- Role policy tests (disallowed tools blocked).
- Orchestrator handoff tests with mock model.
- End-to-end fixture task: bug fix with tests.

**Acceptance Criteria**
- Agent can complete a multi-step coding task using role handoffs on a fixture project.

---

### Phase 8 — Testing, Debugging, Hardening

**Objectives**
- Make system reliable under real usage.

**Deliverables**
- Expanded test suite, error recovery, performance tuning.
- Memory pressure handling and graceful degradation.
- Improved diagnostics and crash recovery.

**Key Tasks**
- Add pytest-qt coverage for critical UI flows.
- Add long-running session soak tests.
- Add model timeout/retry/fallback behavior.
- Optimize indexing and editor performance for medium projects.
- Add telemetry dashboard for RAM, model status, queue depth.

**Tests**
- Full regression suite.
- Performance smoke benchmarks.
- Failure-injection tests (model server down, tool timeout, patch conflict).

**Acceptance Criteria**
- Stable operation on representative projects; no critical data-loss or sandbox escape defects.

---

### Phase 9 — MCP & Advanced Integrations

**Objectives**
- Extend agent capabilities through controlled external tools.

**Deliverables**
- MCP client and server configuration UI.
- MCP tool discovery, permission mapping, and audit logging.
- Optional research workflows using approved MCP servers.

**Key Tasks**
- Implement MCP transport/config schema.
- Map MCP tools into ToolDispatcher with namespacing.
- Add per-server trust/approval settings.

**Tests**
- MCP mock server integration tests.
- Permission and audit tests for MCP tool calls.

**Acceptance Criteria**
- User can configure an MCP server and agent can use approved MCP tools safely.

---

### Phase 10 — Local Verification & Hardening

**Objectives**
- Make daily local use reliable from the IDE. Deployment and installers are out of scope.

**Deliverables**
- Local dev launcher (`scripts/dev.py`), check/clean scripts.
- `docs/LOCAL_DEVELOPMENT_GUIDE.md`.
- Local configuration via `.env` (optional) and env path overrides.

**Key Tasks**
- Keep restart-on-save working from the IDE.
- Verify lint, tests and fresh-checkout setup on the local machine.
- Document local model setup and troubleshooting.

**Tests**
- Run checks from a clean checkout state.
- Startup, open project, edit, chat, agent tool execution smoke test.

**Acceptance Criteria**
- `python -m pip install -e .[dev]` then `python scripts/dev.py` runs the app with no
  deployment configuration and no paid API key.

## 5. Cross-Cutting Milestones

| Milestone | Gate | Evidence |
|-----------|------|----------|
| ARM64 Dependency Validation | Before Phase 2 deep work | Dependency matrix with versions/wheels |
| Memory Baseline | End of Phase 4 | Idle/load/inference memory report |
| Safe Tooling Gate | End of Phase 6 | Security test pass + approval audit |
| Agent MVP | End of Phase 7 | Fixture repo autonomous task demo |
| Release Candidate | End of Phase 10 | Packaged build + smoke checklist |

## 6. Testing Cadence

- **Per PR/change set**: relevant unit tests + lint/type checks.
- **Per phase**: phase acceptance suite, regression smoke, documentation update.
- **Before release**: full suite, security checks, packaging smoke, manual exploratory test.

## 7. Documentation Cadence

- Update `README.md` for setup/run changes.
- Update architecture/technical decisions when boundaries change.
- Maintain `CHANGELOG.md` from Phase 1 onward.
- Record known limitations and ARM64-specific workarounds.