# AURA IDE — Project Structure

## 1. Repository Layout

The project uses a `src/` layout to prevent import ambiguity and keep packaging clean. UI, AI, agent, tools, and storage are separate top-level packages under `aura`.

```text
IDE/
├── docs/
│   ├── architecture/
│   │   └── adr/                        # Architecture Decision Records
│   ├── user/
│   │   ├── getting-started.md
│   │   ├── models.md
│   │   └── troubleshooting.md
│   └── developer/
│       ├── setup.md
│       ├── testing.md
│       └── release.md
├── scripts/
│   ├── dev.py                          # run locally, restart on save
│   ├── check.py                        # lint + tests + compile check
│   └── clean.py                        # remove generated artifacts
├── src/
│   └── aura/
│       ├── __init__.py
│       ├── __main__.py                 # python -m aura
│       ├── app.py                      # application bootstrap
│       ├── core/
│       │   ├── __init__.py
│       │   ├── config.py               # config load/save/defaults
│       │   ├── events.py               # event bus / signals
│       │   ├── commands.py             # command registry/dispatch
│       │   ├── workspace.py            # workspace boundary + recents
│       │   ├── scheduler.py            # background jobs/cancellation
│       │   ├── logging.py              # structured logging setup
│       │   └── types.py                # shared enums/type aliases
│       ├── ui/
│       │   ├── __init__.py
│       │   ├── main_window.py
│       │   ├── theme/
│       │   │   ├── __init__.py
│       │   │   ├── dark.qss
│       │   │   └── tokens.py
│       │   ├── widgets/
│       │   │   ├── __init__.py
│       │   │   ├── project_explorer.py
│       │   │   ├── editor_tabs.py
│       │   │   ├── code_editor.py
│       │   │   ├── terminal_panel.py
│       │   │   ├── chat_panel.py
│       │   │   ├── problems_panel.py
│       │   │   ├── output_panel.py
│       │   │   ├── git_panel.py
│       │   │   └── status_bar.py
│       │   ├── dialogs/
│       │   │   ├── __init__.py
│       │   │   ├── settings_dialog.py
│       │   │   ├── model_dialog.py
│       │   │   ├── approval_dialog.py
│       │   │   └── diff_dialog.py
│       │   └── controllers/
│       │       ├── __init__.py
│       │       ├── editor_controller.py
│       │       ├── agent_controller.py
│       │       └── git_controller.py
│       ├── ai/
│       │   ├── __init__.py
│       │   ├── base.py                 # ProviderAdapter protocol
│       │   ├── model_manager.py
│       │   ├── model_registry.py
│       │   ├── token_budget.py
│       │   ├── prompt_builder.py
│       │   ├── streaming.py
│       │   └── providers/
│       │       ├── __init__.py
│       │       ├── llamacpp.py
│       │       └── ollama.py
│       ├── agent/
│       │   ├── __init__.py
│       │   ├── orchestrator.py
│       │   ├── loop.py                 # plan/act/observe/reflect
│       │   ├── state.py                # state machine/models
│       │   ├── context_manager.py
│       │   ├── session_manager.py
│       │   ├── policies.py             # approvals, role permissions
│       │   ├── prompts/
│       │   │   ├── __init__.py
│       │   │   ├── base.py
│       │   │   ├── architect.py
│       │   │   ├── planner.py
│       │   │   ├── developer.py
│       │   │   ├── debugger.py
│       │   │   ├── testing.py
│       │   │   ├── reviewer.py
│       │   │   └── research.py
│       │   └── roles/
│       │       ├── __init__.py
│       │       ├── registry.py
│       │       └── profiles.py
│       ├── tools/
│       │   ├── __init__.py
│       │   ├── base.py                 # Tool protocol, ToolResult
│       │   ├── dispatcher.py
│       │   ├── schemas.py              # Pydantic arg schemas
│       │   ├── permissions.py
│       │   ├── filesystem.py           # list/read/write/create/delete
│       │   ├── patch.py                # apply_patch
│       │   ├── search.py               # search_code
│       │   ├── shell.py                # run_command/run_tests
│       │   ├── git.py                  # git_status/git_diff
│       │   └── mcp_bridge.py
│       ├── index/
│       │   ├── __init__.py
│       │   ├── file_index.py
│       │   ├── symbol_index.py
│       │   ├── search_index.py
│       │   └── tree_sitter.py
│       ├── integrations/
│       │   ├── __init__.py
│       │   ├── git.py
│       │   ├── terminal.py
│       │   └── mcp/
│       │       ├── __init__.py
│       │       ├── client.py
│       │       ├── config.py
│       │       └── registry.py
│       └── storage/
│           ├── __init__.py
│           ├── db.py                   # SQLite connection/migrations
│           ├── migrations/
│           │   ├── __init__.py
│           │   └── 0001_initial.py
│           ├── repositories/
│           │   ├── __init__.py
│           │   ├── sessions.py
│           │   ├── tasks.py
│           │   ├── audit.py
│           │   └── settings.py
│           └── models.py               # persisted record models
├── tests/
│   ├── conftest.py
│   ├── unit/
│   │   ├── core/
│   │   ├── ai/
│   │   ├── agent/
│   │   ├── tools/
│   │   ├── index/
│   │   └── storage/
│   ├── integration/
│   │   ├── test_agent_loop.py
│   │   ├── test_tool_dispatcher.py
│   │   ├── test_git_integration.py
│   │   └── test_model_adapters.py
│   ├── ui/
│   │   ├── test_main_window.py
│   │   └── test_editor.py
│   └── fixtures/
│       ├── sample_workspace/
│       └── mock_llm_responses/
├── .gitignore
├── AGENTS.md                           # optional local agent instructions
├── CHANGELOG.md
├── DEVELOPMENT_ROADMAP.md
├── PROJECT_STRUCTURE.md
├── README.md
├── SYSTEM_ARCHITECTURE.md
├── TECHNICAL_DECISIONS.md
├── pyproject.toml
└── uv.lock / requirements lock          # chosen lock format
```

## 2. Module Responsibilities

| Path | Responsibility | Depends On | Must Not Depend On |
|------|----------------|------------|--------------------|
| `src/aura/ui/` | Qt widgets, dialogs, view models/controllers | `core`, DTOs/contracts | `tools` internals, raw SQLite |
| `src/aura/core/` | App lifecycle, config, events, workspace, scheduler | stdlib, Pydantic, Qt core | AI provider implementations |
| `src/aura/ai/` | Model/provider abstraction, streaming, token budgeting | `core` contracts | `ui` widgets, tool execution |
| `src/aura/agent/` | Planning, role orchestration, context, session logic | `ai`, `tools` interfaces, `storage` | Qt widgets |
| `src/aura/tools/` | Validated tool implementations and dispatcher | `core`, `integrations`, `index` | `ui`, provider-specific code |
| `src/aura/index/` | File/symbol/search indexing | `core`, filesystem | `agent` orchestration |
| `src/aura/integrations/` | Git, terminal, MCP adapters | `core` | `ui` |
| `src/aura/storage/` | SQLite schema, migrations, repositories | `core` models | `ui`, `ai` |

## 3. Dependency Direction

```text
UI -> Core <- Storage
UI -> Agent -> AI
        \-> Tools -> Integrations
              \-> Index
```

Rules:
- Dependencies point inward toward stable contracts.
- `ui` never imports `storage` repositories directly; it goes through services/controllers.
- `agent` uses tool interfaces and dispatcher, not concrete shell/file implementation details where avoidable.
- `ai` providers implement a common adapter interface; no provider-specific branching outside `ai/providers`.

## 4. Key Files and Responsibilities

### Root

- `pyproject.toml`: package metadata, dependencies, entry points, tool config (pytest, ruff, mypy, coverage).
- `README.md`: setup, run, model configuration, development commands.
- `CHANGELOG.md`: user-visible changes by release.

### `src/aura/app.py`

Application composition root:
- initialize logging/config/db;
- create services;
- wire event bus and controllers;
- launch Qt application.

### `src/aura/core/config.py`

Pydantic config schema:
- workspace settings;
- model/provider settings;
- permission defaults;
- UI layout preferences;
- telemetry/memory limits.

### `src/aura/tools/dispatcher.py`

Central enforcement point:
- schema validation;
- workspace sandbox check;
- permission decision;
- audit logging;
- timeout/cancellation;
- normalized `ToolResult`.

### `src/aura/agent/orchestrator.py`

Task lifecycle owner:
- accept user goal;
- select initial role;
- create/persist plan;
- run execution loop;
- emit UI events;
- handle stop/cancel/approval waits.

### `src/aura/storage/db.py`

SQLite lifecycle:
- connection management;
- pragmas (`WAL`, foreign keys);
- migration runner;
- backup/checkpoint utilities.

## 5. Configuration and Runtime Data

User data is stored outside the source tree:

```text
%APPDATA%/AURA_IDE/
├── config.json
├── state.db
├── logs/
│   └── aura.log
├── cache/
│   ├── index/
│   └── models/
├── models/
│   └── registry.json
└── sessions/
    └── exports/
```

Notes:
- `state.db` holds sessions, tasks, tool audit, and settings metadata.
- Large model files may live in user-selected directories; registry stores references, not copies by default.
- Logs rotate and redact sensitive values.

## 6. Test Layout

- `tests/unit/`: fast, isolated, no real model server or UI unless mocked.
- `tests/integration/`: temp workspace, SQLite, Git CLI, mock HTTP providers.
- `tests/ui/`: pytest-qt smoke/behavior tests.
- `tests/fixtures/`: small sample repos and scripted LLM outputs for deterministic agent tests.

Naming convention: `test_<module>_<behavior>.py`.

## 7. Initial `pyproject.toml` Dependency Groups

```toml
[project]
dependencies = [
  "PySide6>=6.7",
  "pydantic>=2.7",
  "httpx>=0.27",
  "platformdirs>=4.2",
  "psutil>=6.0",
]

[project.optional-dependencies]
editor = ["PySide6-QScintilla>=2.14"]
index = ["tree-sitter>=0.23"]
dev = [
  "pytest>=8.2",
  "pytest-qt>=4.4",
  "pytest-cov>=5.0",
  "ruff>=0.5",
  "mypy>=1.10",
]
```

The exact versions must be validated against Windows ARM64 wheels during Phase 0. Optional groups allow graceful degradation if a component needs a temporary fallback.