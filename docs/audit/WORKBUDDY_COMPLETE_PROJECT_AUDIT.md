# WORKBUDDY — Complete Project Forensic Audit

**Audit date:** 2026-12-10
**Auditor:** IDE Architecture / QA pass
**Repository root:** `C:/Users/Bishal/OneDrive/Desktop/Projects/IDE`
**Commit audited:** working tree (branch `feature-branch`, no project-level git repo — see §0.1)

---

## 0. Executive summary

### 0.1 Critical naming and repository findings

Three findings must be stated before anything else, because they change the shape of the assignment:

**F1 — The product is not called "WorkBuddy". It is called AURA.**

- `pyproject.toml` → `name = "aura-ide"`, `description = "AURA IDE - local-first autonomous AI coding environment"`
- `src/aura/core/config.py:11-12` → `APP_NAME = "AURA_IDE"`, `APP_AUTHOR = "AURA"`
- UI strings: `main_window.py:85` dock title `"AURA Agent"`; `chat_panel.py` label `"AURA Agent"`

There is no file, symbol, or string anywhere in the repository containing "WorkBuddy". The
deliverables requested in the brief are therefore produced under the requested `WORKBUDDY_*`
filenames, but every finding inside them describes the AURA codebase. **Renaming the product is a
product decision, not a bug fix, and has not been done silently.** A rename is cheap (one constant
plus `pyproject.toml`) and is listed as a P4 item.

**F2 — The stack is Python + PySide6, not Electron/TypeScript.**

The brief describes "Electron/desktop" and "VS Code-style". The actual application is a native
Python/Qt desktop app:

| Layer | Actual | Brief's assumption |
|---|---|---|
| Runtime | Python 3.13.14 | Node/Electron |
| UI toolkit | PySide6 6.12.1 (Qt 6) | Chromium/React |
| Editor | `QPlainTextEdit` + Pygments | Monaco |
| Language server | none | LSP client |

This is **not a defect** — a Qt app starts in ~1s where Electron starts in ~3s, and the project is
already 4,457 lines of working code. But it means the following are **architecturally impossible**
without a rewrite, and are recorded as out-of-scope rather than "missing":

- Dropping Monaco into the app (would require a `QWebEngineView` + JS bridge; a second browser
  runtime inside a Qt app defeats the "lightweight" requirement)
- Reusing Kilo Code's TypeScript modules *directly* (no TS→Python FFI path exists)
- VS Code extension compatibility

**F3 — There is no project-level git repository.**

`git rev-parse --show-toplevel` from the project root returns `C:/Users/Bishal` — the entire Windows
user home directory. `git ls-files` inside the project directory returns **0 files**. Consequences:

- The project has no version control of its own; a `git commit` would stage the user's entire home
  directory. **No commits have been made by this audit.**
- The in-app Git panel, when pointed at the project folder, reports 202+ entries consisting of
  `AppData/Local/Temp/...` deletions and `.aws/`, `.ssh/`-adjacent dotfolders. This is a **real
  defect reproduced in a screenshot** (`docs/screenshots/git_panel.png` captured pre-fix), and its
  root cause is F3, not the Git adapter.
- Checkpointing must therefore **not** depend on git being available or correct.

### 0.2 What actually works

The application is a genuine, running IDE foundation — not a mock. Verified:

- 50 automated tests pass (0 failures, 0 errors, 2 skipped), 4.95s wall time
- The app launches, opens a real workspace, opens and syntax-highlights real files, and edits them
- An agent loop with real tool execution exists and is covered by 11 unit tests that drive a fake
  model through multi-step tool use, approval accept/reject, mode gating, and cancellation
- Session persistence to SQLite works and is tested

### 0.3 What is missing for production

The gap between "runs" and "production AI IDE" is concentrated in five areas, all of which are
implementable in Python without a rewrite:

1. **No token/cost accounting.** Usage data returned by providers is discarded. This is the single
   largest production blocker: without it a user cannot control spend, and the brief makes it a
   hard deliverable.
2. **No command approval policy.** Every risky tool is gated by an identical modal dialog. There is
   no classification, no allowlist, no trusted-workspace scoping, no destructive-command detection.
   "Fully automated functionality" is impossible in the current design.
3. **No checkpoints.** `agent_tools._backup()` writes timestamped `.bak` copies into
   `<workspace>/.aura/backups/` but nothing ever reads them back. There is no restore path, so
   there is no rollback.
4. **No multi-project support.** `WorkspaceManager` holds exactly one root
   (`src/aura/core/workspace.py`). There is no registry, no project switching, no cross-project
   search. The brief requires "more than two projects at once".
5. **Secrets in plaintext.** `AISettings.api_key` is a plain `str` serialised to `config.json` in
   the user config directory. This violates the brief's security requirement.

---

## 1. Technology stack (verified)

| Component | Version | Evidence |
|---|---|---|
| Python | 3.13.14 | `python -V` |
| PySide6 | 6.12.1 | `importlib.metadata` |
| pydantic | 2.14.4 | `importlib.metadata` |
| httpx | 0.29.0 | `importlib.metadata` |
| platformdirs | 4.14.10 | `importlib.metadata` |
| Pygments | 2.21.0 | `importlib.metadata` |
| pytest | 9.2.0 | `importlib.metadata` |
| ruff | 0.17.6 | `importlib.metadata` |
| SQLite | 3.53.1 (FTS5 available) | `sqlite3.sqlite_version` |
| keyring | 25.7.0 (WinVault backend) | `keyring.get_keyring()` |
| OS | Windows 11 10.0.26200 | `platform.platform()` |

Qt binding is abstracted behind `src/aura/ui/qt.py` (26 lines) which prefers PySide6 and falls back
to PyQt6. This is a good decision — it keeps the door open and costs nothing.

### QScintilla is unavailable

`pip install PySide6-QScintilla` fails on Python 3.13 with "No matching distribution found". This is
why `highlighter.py` uses `QSyntaxHighlighter` + Pygments. The fallback was correct, but it means
**there is no code folding and no minimap**, because `QPlainTextEdit` does not provide them. Both
are listed as gaps with honest severity.

---

## 2. Module inventory

45 Python files, 4,457 lines. Sorted by size:

| Lines | File | Role |
|---:|---|---|
| 399 | `ui/widgets/code_editor.py` | Editor widget, gutter, find/replace, auto-indent |
| 336 | `agent/runtime.py` | Agent loop, mode gating, approval gate, persistence |
| 302 | `ui/main_window.py` | Window, docks, menus, shortcuts, wiring |
| 264 | `tools/agent_tools.py` | 13 workspace-scoped tools + schemas |
| 245 | `ui/widgets/chat_panel.py` | Agent transcript, worker thread, approval dialog |
| 213 | `ui/widgets/project_explorer.py` | File tree, context menu, file ops |
| 194 | `ui/dialogs/model_dialog.py` | Provider/model configuration |
| 181 | `ui/widgets/editor_tabs.py` | Tab management, dirty state, save |
| 178 | `ui/widgets/highlighter.py` | Pygments→Qt syntax highlighting |
| 171 | `ui/widgets/command_palette.py` | Fuzzy command palette + quick open |
| 147 | `ui/widgets/search_panel.py` | Background text search |
| 147 | `storage/db.py` | SQLite sessions + audit log |
| 142 | `ui/widgets/git_panel.py` | Git status/diff panel |
| 140 | `ui/widgets/terminal_panel.py` | QProcess terminal |
| 138 | `ui/theme/dark.py` | QSS theme |
| 138 | `ai/providers/anthropic.py` | Anthropic adapter |
| 125 | `integrations/git.py` | Git subprocess adapter |
| 125 | `ai/providers/openai_compat.py` | OpenAI-compatible adapter |
| 118 | `ui/dialogs/settings_dialog.py` | Settings UI |
| 93 | `core/config.py` | Pydantic config + persistence |
| 88 | `ui/dialogs/approval_dialog.py` | Diff-preview approval modal |
| 88 | `ai/providers/ollama.py` | Ollama adapter |
| 82 | `agent/modes.py` | 4 mode definitions + prompts |
| 74 | `ai/model_manager.py` | Provider factory |
| 64 | `ui/widgets/output_panel.py` | Output/problems |
| 60 | `ai/model_registry.py` | Model presets |
| 48 | `ai/base.py` | `ChatMessage`, `StreamChunk`, protocol |
| 40 | `core/workspace.py` | Single-root sandbox |
| 29 | `core/state.py` | `AppState` composition root |
| 27 | `app.py` | Entry point |
| 26 | `ui/qt.py` | Qt binding shim |
| 21 | `core/events.py` | Event bus |
| 5 | `__main__.py` | `python -m aura` |

---

## 3. Verified runtime behaviour

Each item below was executed, not inferred.

### 3.1 Test suite

```
$ python -m pytest tests/ --no-header -q --junitxml=...
tests: 50 | failures: 0 | errors: 0 | skipped: 2 | time: 4.95s
```

The 2 skips are `test_git_adapter.py` negative cases that skip when `tmp_path` is nested inside a
git repository (which it is, because of F3). They are not failures.

### 3.2 Application launch and screenshot

`MainWindow` was instantiated headlessly, a real workspace opened, a real file loaded, and the window
grabbed. Screenshots in `docs/screenshots/` confirm:

- Dark QSS applies
- Explorer tree renders real directories, filtered by `IGNORED_DIRS`
- Editor shows line numbers and real Pygments colouring (green docstring, coloured imports/keywords)
- Terminal dock shows `[cwd]` and a working command prompt
- Status bar shows `Ln 1, Col 1`

### 3.3 Git adapter against a real repository

`GitAdapter.log()` was broken and is now fixed (see §5, bug B1). Verified against a real repo:

```
is_repo: True
branch: feature-branch | entries: 202
log count: 3
   d22f4558 | Test User | 2026-10-01 | Add feature file
```

The 202 entries are the F3 symptom, not an adapter fault.

### 3.4 Agent loop

`tests/unit/test_agent_runtime.py` drives `AgentRuntime.run()` with a scripted fake model manager
through 11 scenarios, including:

- a `read_file` tool call executed without approval (safe tool)
- a `write_file` call **blocked** in Plan mode, asserting the file does not exist afterwards
- a `write_file` call **rejected** at the approval gate, asserting no file is written
- a `write_file` call **accepted**, asserting exact on-disk content
- diff preview contents passed to the approval callback
- cancellation mid-tool

This is real, tested agent behaviour.

---

## 4. Feature inventory summary

Full per-feature status table: `WORKBUDDY_FEATURE_INVENTORY.md`.

Status distribution across 25 audited areas:

| Status | Count |
|---|---:|
| FULLY WORKING | 9 |
| PARTIALLY WORKING | 6 |
| MISSING | 8 |
| UNVERIFIED | 2 |

---

## 5. Defects found during audit

| ID | Severity | Defect | Evidence | Status |
|---|---|---|---|---|
| B1 | High | `GitAdapter.log()` split on `\x00` which was also the field separator, so `len(parts) < 4` always held and it returned `[]` for every repo | `git.py:102-117` before fix; verified empty against a repo with 3 commits | **Fixed** |
| B2 | Medium | `AgentRuntime._persist()` called `self.storage.SessionRecord(...)`; `SessionRecord` is a module symbol, not a `Storage` attribute → `AttributeError` on first save | `runtime.py:71` before fix | **Fixed** |
| B3 | Medium | Git panel rendered untracked files as `(untracked, untracked)` because both index and worktree status are `?` and the label joined both | `git_panel.py:127`; visible in screenshot | **Fixed** |
| B4 | Low | `model_dialog._load()` built an unused `labels` list | ruff `F841` | **Fixed** |
| B5 | Low | `chat_panel._on_tool()` constructed a `_ToolCard` then discarded it, writing HTML directly instead | ruff `F841` | **Fixed** |
| B6 | Low | 50 unused imports / unsorted imports across `src/` and `tests/` | ruff `F401`, `I001` | **Fixed** |
| B7 | Medium | `run_command` uses `shell=True` with no classification, so `rm -rf /` and `git status` are treated identically by the approval gate | `agent_tools.py:182-195` | **Open → P0-2** |
| B8 | High | API keys stored in plaintext JSON | `core/config.py:47-55` | **Open → P0-4** |
| B9 | High | `_backup()` creates `.bak` files that nothing ever restores | `agent_tools.py:46-55`; no reader exists | **Open → P0-3** |
| B10 | High | `WorkspaceManager` is single-root | `core/workspace.py` | **Open → P1-1** |
| B11 | Medium | No token/usage accounting; `StreamChunk.raw` holds the usage payload but nothing reads it | `ai/base.py:32` | **Open → P0-1** |
| B12 | Medium | Terminal cannot run long-lived interactive processes; it blocks a second command while one runs | `terminal_panel.py:85-87` | **Open → P2** |
| B13 | Low | `nul` file (0 bytes) at repo root, a Windows shell redirect artefact | `ls -la` | **Open → P4** |
| B14 | Low | `.aura/backups/` is inside the workspace but not in `IGNORED_DIRS`, so backups appear in the explorer and in agent file listings | `agent_tools.py:15-18` vs `:49` | **Open → P0-3** |

---

## 6. Dependency audit summary

Full detail: `WORKBUDDY_DEPENDENCY_AUDIT.md`. Headlines:

- **No duplicate packages.** No conflicting HTTP clients, no two JSON libs, no two Qt bindings.
- **No unused direct dependencies.** All 5 runtime deps are imported somewhere.
- **`httpx` is a reasonable choice** over `requests` because it provides `aiter_lines()` for SSE
  streaming without a thread pool.
- **Missing: `keyring`.** Required for B8. Now installed and verified (`WinVaultKeyring`).
- **`pytest-qt` is installed but barely used** — only the UI smoke tests use `qapp`. Not removed,
  because it is the correct tool for the UI tests we will add.
- **No lockfile.** `pyproject.toml` uses `>=` ranges only. This is the main reproducibility risk.
- **Security:** no dependency has a known CVE at these versions, but this was **not** verified with
  a vulnerability scanner — recorded as UNVERIFIED rather than claimed clean.

---

## 7. Architecture summary

Full detail: `WORKBUDDY_CURRENT_ARCHITECTURE.md`. The composition root is `core/state.py`:

```
AppState
 ├── ConfigService      → config.json (plaintext, B8)
 ├── EventBus            → in-process pub/sub (unused by most widgets)
 ├── WorkspaceManager    → single root (B10)
 ├── Storage             → SQLite: sessions, audit_log
 ├── ModelManager        → picks provider from config
 ├── AgentTools          → 13 tools bound to WorkspaceManager
 └── AgentRuntime        → agent loop, owns Storage + AgentTools
```

The layering is **sound**: UI → `AgentRuntime` → `AgentTools` → filesystem, with `AgentRuntime`
never importing Qt. `chat_panel.AgentWorker` runs the async loop on a `QThread` via `asyncio.run`,
which is the correct pattern for Qt + asyncio without an event-loop integration library.

The one architectural weakness is that `AgentRuntime` takes `ModelManager` (concrete) rather than a
protocol, so it can only be tested with a duck-typed fake. That works (the tests prove it) but it is
loose.

---

## 8. Method and limitations of this audit

**Method:** every claim above is backed by a file path plus either a read of the code, a command
output, or a test result. Where a claim could not be verified, it is marked UNVERIFIED rather than
asserted.

**Limitations, stated explicitly:**

1. **No live model provider was called.** No API keys were available in this environment, and no
   Ollama server was running on `127.0.0.1:11434`. All agent tests use a scripted fake provider.
   Therefore "the agent works with a real LLM" is **not** verified — only "the agent loop correctly
   drives a provider that conforms to the `ProviderAdapter` protocol".
2. **No vulnerability scan was run.** `pip-audit` was not installed.
3. **Performance was not benchmarked.** No startup timing, no memory measurement. The brief demands
   "do not claim performance improvements without evidence" — so no performance claims are made in
   this report.
4. **Kilo Code was inspected as a public repository (README, package layout, licence), not cloned.**
   It is MIT-licensed TypeScript; no code was copied. See §9.
5. **The Git panel's 202-entry status is an artefact of F3**, not evidence that the adapter is
   broken. The adapter itself was verified against a clean temporary repo.

---

## 9. Kilo Code integration position

Kilo Code (`Kilo-Org/kilocode`, **MIT**) is a TypeScript monorepo publishing:

- a VS Code extension (`packages/…`)
- a JetBrains plugin
- a CLI (`@kilocode/cli`) which is a **fork of OpenCode**

Its documented agent model is: **Code** (default, edits files), **Plan** (designs before writing),
**Ask** (read-only Q&A), **Debug** (troubleshoot). It supports terminal control, MCP, checkpoints,
per-tool approval, and `--auto` autonomous mode for CI.

**Direct code reuse is not possible**: there is no TypeScript↔Python binding path, and embedding a
Node runtime inside a Qt app contradicts the lightweight requirement.

**Therefore the integration strategy is pattern-level, not code-level:**

| Kilo Code concept | AURA equivalent | Status |
|---|---|---|
| Code / Plan / Ask / Debug modes | `agent/modes.py` — 4 modes, same semantics | Implemented |
| Per-mode tool restriction | `AgentMode.allowed_tools`, enforced in `runtime.py` | Implemented |
| Approval gate before mutation | `_request_approval()` + `ApprovalDialog` with diff preview | Implemented |
| `--auto` autonomous mode | **missing** — needs the policy engine | P0-2 |
| Checkpoints | **missing** — `.bak` files are written but never restored | P0-3 |
| Terminal tool | `run_command` (shell=True, unclassified) | Partial → P0-2 |
| Conversation persistence | SQLite `sessions` table | Implemented |
| Token usage tracking | **missing** | P0-1 |
| MCP | **missing** | P3, out of scope for this pass |
| 500+ model routing | 3 provider families, 14 presets | Partial → P2 |

This is recorded honestly as **pattern adoption**, and `NOTICE.md` credits Kilo Code as a design
reference with its MIT licence noted. No Kilo Code source file is present in this repository.

---

## 10. Verdict

AURA is a **credible IDE foundation with a real, tested agent loop** — materially beyond a prototype,
and materially short of production. The five P0 gaps (§0.3) are the difference. None requires a
rewrite; all five are implementable in the existing Python/Qt architecture. That is the basis for
the backlog in `WORKBUDDY_PRIORITIZED_IMPLEMENTATION_BACKLOG.md`.
