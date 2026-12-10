# WORKBUDDY / AURA — Current Architecture

**As-built description of the codebase as audited on 2026-12-10.**
Everything here describes what exists, not what is planned. Planned changes are in
`docs/architecture/WORKBUDDY_TARGET_ARCHITECTURE.md`.

---

## 1. Process model

Single OS process. No main/renderer split (this is Qt, not Electron). No IPC.

```
python -m aura
  └── aura/__main__.py          (5 lines)
        └── aura/app.py:main()  (27 lines)
              ├── QApplication + DARK_QSS
              ├── AppState()            ← composition root
              ├── MainWindow(state)
              └── app.exec()
```

`app.py` is the only place that constructs `QApplication`. Everything else receives objects.

---

## 2. Composition root

`src/aura/core/state.py` (29 lines) is the dependency graph:

```python
@dataclass
class AppState:
    config_service: ConfigService = field(default_factory=ConfigService)
    events: EventBus = field(default_factory=EventBus)
    workspace: WorkspaceManager = field(default_factory=WorkspaceManager)
    storage: Storage = field(default_factory=Storage)
    model_manager: ModelManager | None = None
    agent_tools: AgentTools | None = None
    agent_runtime: AgentRuntime | None = None

    def initialize(self) -> None:
        cfg = self.config_service.load()
        self.model_manager = ModelManager(cfg)
        self.agent_tools = AgentTools(self.workspace)
        self.agent_runtime = AgentRuntime(
            self.model_manager, self.agent_tools, storage=self.storage
        )
```

Dependency direction is strictly one-way:

```
ui/  ──────►  agent/  ──────►  tools/  ──────►  core/workspace  ──────►  filesystem
  │              │
  │              └──────►  ai/  ──────►  providers/  ──────►  httpx ──►  HTTP
  └──────►  core/state, core/config, core/events
```

`agent/runtime.py` imports **no Qt**. This is deliberate and is what makes the 11 runtime tests
possible without a display. It is the single most important architectural property to preserve.

---

## 3. Layer by layer

### 3.1 `core/`

| Module | Lines | Responsibility |
|---|---:|---|
| `config.py` | 93 | Pydantic models + JSON persistence via `platformdirs` |
| `workspace.py` | 40 | **Single-root** path sandbox (`resolve()` raises `PermissionError` outside root) |
| `state.py` | 29 | Composition root |
| `events.py` | 21 | `EventBus` — declared, lightly used |

`WorkspaceManager.resolve()` is the security boundary for every file tool:

```python
def resolve(self, path: str | Path) -> Path:
    target = (self.root / path).resolve() if not Path(path).is_absolute() else Path(path).resolve()
    if not self.is_within_workspace(target):
        raise PermissionError(f"Path outside workspace: {path}")
    return target
```

Every `AgentTools` method routes through it. This is correct and is the reason path traversal is not
in the gap list.

**Limitation:** exactly one `root`. There is no way to express "these three folders are one task".

### 3.2 `storage/`

`db.py` (147 lines). SQLite, WAL mode, `PRAGMA user_version = 1`.

```sql
CREATE TABLE sessions (
    id TEXT PRIMARY KEY,
    workspace_root TEXT NOT NULL,
    mode TEXT NOT NULL DEFAULT 'code',
    created_at REAL NOT NULL,
    updated_at REAL NOT NULL,
    messages_json TEXT NOT NULL
);

CREATE TABLE audit_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id TEXT NOT NULL,
    tool_name TEXT NOT NULL,
    args_json TEXT NOT NULL,
    result_json TEXT,
    approved INTEGER NOT NULL DEFAULT 0,
    created_at REAL NOT NULL,
    FOREIGN KEY (session_id) REFERENCES sessions(id) ON DELETE CASCADE
);
```

API: `save_session`, `load_session`, `list_sessions(workspace_root)`, `delete_session`, `log_audit`.

**Notes:**
- The schema uses `CREATE TABLE IF NOT EXISTS` with a hardcoded `user_version = 1`. There is **no
  migration runner** — adding a table later means either editing `SCHEMA` (works, because of
  `IF NOT EXISTS`) or writing a real migration. A migration runner is a P4 item.
- `log_audit` exists but **nothing calls it**. The approval path never writes an audit row. This is
  a real gap: the brief requires command audit history.
- A fresh `sqlite3.connect()` is opened per call. Simple and correct, but ~0.3 ms overhead per
  operation; fine at current call volume, a bottleneck if usage tracking writes per-token.

### 3.3 `ai/`

```
base.py            ChatMessage, ModelInfo, StreamChunk, ProviderAdapter (Protocol)
model_manager.py   reads config → constructs provider → forwards chat()
model_registry.py  14 static ModelPreset entries
providers/
  ollama.py         POST {base}/api/chat, NDJSON stream
  openai_compat.py  POST {base}/chat/completions, SSE stream, tool-call accumulation
  anthropic.py      POST {base}/v1/messages
```

`ModelManager._provider_config()` hardcodes per-provider defaults:

| provider | default base_url | default model |
|---|---|---|
| `ollama` | `http://127.0.0.1:11434` | `qwen2.5-coder:3b` |
| `llamacpp` | `http://127.0.0.1:8080/v1` | `local-model` |
| `anthropic` | `https://api.anthropic.com` | — |
| `openai` | `https://api.openai.com/v1` | — |

Anything else falls through to `OpenAICompatibleProvider`, which means **adding a new
OpenAI-compatible provider requires no code** — only a `base_url` and `api_key`. This is a
strength: Gemini's OpenAI-compatible endpoint and Ollama Cloud both work through it today by typing
a URL, and formalising that as presets is P2-1, not new plumbing.

**Critical gap:** `StreamChunk.raw` carries the provider's full response object, which for OpenAI
contains `usage: {prompt_tokens, completion_tokens, total_tokens}` and for Ollama contains
`prompt_eval_count` / `eval_count`. **Nothing reads `raw`.** Usage is received and discarded on every
request.

### 3.4 `tools/`

`agent_tools.py` (264 lines) — 13 tools, all bound to one `WorkspaceManager`:

| Tool | Risky | Notes |
|---|---|---|
| `list_files` | no | depth + entry caps |
| `get_file_info` | no | |
| `read_file` | no | line range |
| `search_files` | no | filename substring |
| `search_code` | no | line-by-line substring, 1 MB file cap |
| `get_workspace_info` | no | |
| `get_command_output` | no | for async ids |
| `write_file` | **yes** | creates `.bak` (B9) |
| `edit_file` | **yes** | exact-match, rejects ambiguous |
| `delete_file` | **yes** | `shutil.rmtree` for dirs |
| `run_command` | **yes** | `shell=True`, no classification (B7) |
| `run_python` | **yes** | string-interpolates `sys.executable` |
| `run_project` | **yes** | guesses pytest/npm |

`TOOL_SCHEMAS` (line 248+) is a hand-written JSON-schema list passed straight to the provider.
`RISKY_TOOLS` is a flat set of 7 names.

**Observations:**
- `search_code` is O(files × lines) with no index. On a 50k-line repo this is ~1s per call; the agent
  may call it several times per task. An index is P1-2.
- `_commands` dict and `get_command_output` / `stop_command` imply async process support, but
  **nothing ever populates `_commands`** — `run_command` uses blocking `subprocess.run`. So
  `stop_command` can only ever raise `ToolError`. This is dead surface area (a defect, not a feature).

### 3.5 `agent/`

**`modes.py`** (82 lines):

| mode | `allowed_tools` | intent |
|---|---|---|
| `code` | `None` (all) | implement |
| `plan` | read-only set | design, no writes |
| `ask` | read-only set | Q&A, no writes |
| `debug` | `None` (all) | diagnose + fix |

Each mode carries a `system_prompt` and `label`.

**`runtime.py`** (336 lines) — the core loop:

```
run(session_id, user_text, on_delta, on_status, on_tool, on_tool_result, on_approval, max_steps=20)
  │
  ├─ append user message
  └─ for step in range(max_steps):
       ├─ 1. stream model → accumulate text + tool_calls
       ├─ 2. append assistant message, _persist()
       ├─ 3. if no tool calls → return text
       └─ 4. for each tool call:
              ├─ cancel check
              ├─ mode.allowed_tools gate        → "not allowed in Plan mode"
              ├─ if name in RISKY_TOOLS:
              │     old_text, new_text = _diff_preview(...)
              │     approved = await _request_approval(...)   ← asyncio.Future, 300s timeout
              │     if not approved → "User rejected action"
              ├─ result = await asyncio.to_thread(self._tool_dispatch, name, args)
              └─ append tool message
```

`_request_approval` creates an `asyncio.Future`, stores it in `self._approvals[aid]`, calls the UI
callback, then `await asyncio.wait_for(fut, 300)`. The UI resolves it from the Qt thread via
`runtime.resolve_approval(aid, bool)`. Because `asyncio.Future.set_result` is not thread-safe by
contract, this relies on the future being resolved while the loop is blocked in `await` — which
holds in practice because the worker thread owns the loop and the UI thread only sets the result.
**This is a latent race** and is noted as a P4 hardening item (correct fix: `loop.call_soon_threadsafe`).

**`_diff_preview()`** computes old/new text for `write_file` and `edit_file` so the approval dialog
can show a unified diff. For `edit_file` it mirrors the tool's replace semantics. Good.

**What is absent from the loop**, relative to the brief's required lifecycle:
checkpoint before mutation, post-task test execution, self-correction on failure, completion report,
resume-after-restart, per-task token accounting.

### 3.6 `integrations/`

`git.py` (125 lines) — `GitAdapter` over `subprocess`, parsing `--porcelain=v1 --branch`:

`is_repo`, `status`, `diff(path, staged)`, `diff_unstaged_for`, `diff_staged_for`, `log(n)`,
`branches`. Raises `GitError` on failure except `is_repo()` which returns `bool`.

`status()` **degrades gracefully** outside a repo (returns `GitStatus(branch="(not a git
repository)")`). This is intentional — a Git panel that throws on a non-repo folder is worse UX.

### 3.7 `ui/`

```
main_window.py      302 lines   QMainWindow, 6 QDockWidgets, 5 menus, 8 shortcuts
widgets/
  code_editor.py    399  QPlainTextEdit + _LineNumberArea + find/replace bar
  editor_tabs.py    181  QTabWidget of CodeEditor, dirty tracking
  chat_panel.py     245  transcript + AgentWorker(QThread) + approval wiring
  project_explorer.py 213 QTreeView + QFileSystemModel + context menu
  highlighter.py    178  PygmentsHighlighter(QSyntaxHighlighter)
  command_palette.py 171  fuzzy palette + quick-open (os.walk indexer)
  search_panel.py   147  QThreadPool search worker
  git_panel.py      142  status tree + diff view
  terminal_panel.py 140  QProcess one-shot commands
  output_panel.py    64  log + problems table
dialogs/
  model_dialog.py   194  provider/model config + test connection
  settings_dialog.py 118  editor/terminal/AI forms
  approval_dialog.py  88  unified diff + Approve/Reject/Session
theme/dark.py       138  QSS
qt.py                26  PySide6→PyQt6 shim
```

**Layout:** `editor_tabs` is the central widget; explorer, search, git, chat are left/right docks;
terminal and output are bottom docks.

**Threading model — this is the part that matters:**

```
Qt main thread                         Worker QThread
─────────────────                      ──────────────
chat_panel._send()
  QThread(self)
  AgentWorker.moveToThread(thread)
  thread.started → worker.run ────────► asyncio.run(runtime.run(...))
                                          ├─ on_delta   ──Signal──► _on_delta   (queued)
                                          ├─ on_status  ──Signal──► _on_status  (queued)
                                          ├─ on_tool    ──Signal──► _on_tool    (queued)
                                          └─ on_approval──Signal──► _on_approval
                                                                       └─ ApprovalDialog.exec()  [blocks Qt thread]
                                                                          └─ runtime.resolve_approval()
```

Signals cross threads as queued connections, which Qt serialises onto the main thread. Correct.

**Editor internals worth knowing:**

- `_LineNumberArea` is a child `QWidget` painted by the editor; `paintEvent` also draws the
  current-line band because `QPlainTextEdit` has no `ExtraSelection` (only `QTextEdit` does — this
  cost a bug fix during development).
- `MAX_HIGHLIGHT_BYTES = 2_000_000` — files above 2 MB skip highlighting. Necessary: Pygments
  re-lexing a 10 MB file on every keystroke would freeze the UI.
- No code folding, no minimap, no LSP, no split editor. `QPlainTextEdit` cannot do folding without
  custom block-state machinery.

---

## 4. Data flow: a full agent turn

```
1. User types in chat_panel.input, presses Enter
2. chat_panel._send()  → creates/uses session via runtime.create_session()
3. QThread + AgentWorker(runtime, session_id, text)
4. worker.run() → asyncio.run(runtime.run(...))
5. runtime: append user msg → _persist() → storage.save_session()  [SQLite write]
6. runtime: ModelManager.chat(messages, tools=TOOL_SCHEMAS, stream=True)
7. ModelManager → provider.chat() → httpx stream
8. per SSE/NDJSON line → StreamChunk(delta=…) → on_delta → Signal → _on_delta → QTextCursor.insertText
9. chunk.done with tool_calls → normalize → append assistant msg → _persist()
10. per tool call:
      - mode gate
      - if risky → on_approval → Signal → ApprovalDialog.exec()  [Qt thread blocks]
                  └─ user clicks → runtime.resolve_approval() → Future resolves
      - asyncio.to_thread(tool_dispatch)  [filesystem / subprocess, off the loop]
      - append tool msg
11. loop back to 6 until no tool calls or max_steps
12. _persist() → worker.finished → thread.quit()
```

**Where this breaks down:**
- Step 8 discards `chunk.raw` → no usage accounting (B11).
- Step 10 has no snapshot step before the write (B9).
- Step 10's approval is binary — no policy, no classification (B7).
- Step 12 persists messages but **not** the token cost, the files changed, or a checkpoint id.

---

## 5. Architectural strengths to preserve

1. **`agent/` has zero Qt imports.** Do not add Qt to the agent layer.
2. **`WorkspaceManager.resolve()` is the single path-safety chokepoint.** Any new file access must go
   through it.
3. **`ProviderAdapter` is a structural Protocol.** A new provider needs no registry edit — just a
   class with `name`, `list_models`, `chat`.
4. **OpenAI-compatible fallthrough** means new providers are configuration, not code.
5. **50 tests including 11 runtime tests** give a real regression gate. Every change below must keep
   them green.

## 6. Architectural weaknesses to fix

1. Single-root workspace (B10) — blocks multi-project.
2. `AgentRuntime` depends on concrete `ModelManager` — prevents clean injection of a usage-aware
   wrapper.
3. `log_audit` is dead code — no audit trail.
4. No migration runner — schema changes are additive-only.
5. Approval is a boolean, not a decision object — cannot express "approve this command for this
   workspace forever".
6. `_commands` / `stop_command` is dead surface — implies async commands that do not exist.
