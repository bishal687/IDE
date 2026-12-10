# AURA IDE — Open-Source Integration Plan

> Scope decision: **desktop**, **Python + PySide6** (build on the existing AURA codebase),
> **reuse proven patterns and modules** from open-source AI coding agents rather than forking
> or vendoring their TypeScript code.

## 1. Why not fork Kilo Code / Cline / Continue?

All of the major AI coding agents in this space are **TypeScript/Node** applications built as
VS Code extensions (a webview UI + extension-host backend). Their value is not in their
`webview-ui` components (which are React inside a VS Code webview and cannot run in Qt), but in
their **agent design**: tool schemas, prompt strategy, approval model, and multi-provider
abstraction.

Forking one of them would mean abandoning the existing Python/PySide6 codebase and maintaining a
large TS monorepo. Vendoring TS modules into a Python app is not possible without a Node bridge.

**Chosen approach:** reimplement the *architecture and contracts* of these projects in Python,
and directly reuse Python-native, permissively licensed libraries where they exist. This gives a
license-clean, single-process, local-first desktop app with no Node runtime dependency.

## 2. Repository Selection & License Matrix

| Repository | License | Stack | What we take |
|---|---|---|---|
| [Kilo-Org/kilocode](https://github.com/Kilo-Org/kilocode) | **MIT** | TS, Bun, VS Code + JetBrains + CLI | Agent mode taxonomy (**Code / Plan / Ask / Debug**), 500+ model catalog concept, mid-task model switching, marketplace notion |
| [cline/cline](https://github.com/cline/cline) | **Apache-2.0** | TS, VS Code webview | Approval-gated tool loop, `ask`/`say` message protocol, plan/act split, diff-before-apply |
| [continuedev/continue](https://github.com/continuedev/continue) | **Apache-2.0** | TS core, VS Code/JetBrains | Model-role config (`chat`/`edit`/`apply`/`autocomplete`), context providers (`@file`, `@codebase`), provider matrix |
| [sst/opencode](https://github.com/sst/opencode) | **MIT** | TS, terminal TUI | Session persistence model, provider registry via models.dev, LSP-aware context |
| [RooCodeInc/Roo-Code](https://github.com/RooCodeInc/Roo-Code) | **Apache-2.0** | TS, VS Code | Custom modes/roles, per-mode tool permissions, checkpoints |
| [microsoft/vscode](https://github.com/microsoft/vscode) | **MIT** | TS, Electron | Layout/UX conventions: command palette, activity bar, quick open, status bar |
| [Textualize/rich](https://github.com/Textualize/rich) | MIT | Python | Not used (Qt owns rendering) |
| [pygments/pygments](https://github.com/pygments/pygments) | **BSD-2** | Python | **Directly used** — syntax highlighting for 500+ languages |
| [ollama/ollama](https://github.com/ollama/ollama) | MIT | Go | HTTP API consumed directly (`/api/chat`, `/api/tags`) |
| [ggml-org/llama.cpp](https://github.com/ggml-org/llama.cpp) | MIT | C++ | OpenAI-compatible server consumed directly (`/v1/chat/completions`) |
| [gitpython-developers/GitPython](https://github.com/gitpython-developers/GitPython) | BSD-3 | Python | Not required — we shell out to `git` CLI (fewer deps, matches VS Code) |

### License compliance notes

- **MIT** and **Apache-2.0** permit commercial and closed-source use with attribution.
  We do **not** copy source code, so no `NOTICE` bundling is required; we credit these projects
  in `NOTICE.md` and in this document as design references.
- **GPL/AGPL projects are excluded** from the dependency graph. `git` CLI usage is a process
  boundary, not linking, so Git's GPL does not propagate to AURA.
- Pygments (BSD-2) is imported as a library; its license text is included in `NOTICE.md`.

## 3. Feature → Source-of-Inspiration Map

| AURA feature | Inspired by | Implementation in AURA |
|---|---|---|
| Multi-tab editor + highlighting | VS Code | `ui/widgets/code_editor.py` — `QPlainTextEdit` + Pygments `QSyntaxHighlighter` |
| File explorer with file ops | VS Code Explorer | `ui/widgets/project_explorer.py` — `QFileSystemModel` + context menu |
| Integrated terminal | VS Code | `ui/widgets/terminal_panel.py` — `QProcess` shell |
| AI chat with streaming | Cline / Kilo | `ui/widgets/chat_panel.py` — worker thread + async stream |
| Agent tool loop | Cline plan/act + Kilo modes | `agent/runtime.py` — step loop, tool dispatch, approval gate |
| Agent modes (Code/Plan/Ask/Debug) | Kilo Code | `agent/modes.py` — mode → system prompt + allowed tools |
| Multi-model support | Continue model roles / OpenCode registry | `ai/model_manager.py` + `ai/model_registry.py` |
| Git status/diff | VS Code SCM | `integrations/git.py` + `ui/widgets/git_panel.py` |
| Command palette / quick open | VS Code | `ui/widgets/command_palette.py` |
| Session persistence | OpenCode | `storage/db.py` + `storage/repositories/sessions.py` |
| Context providers (`@file`, `@codebase`) | Continue | `agent/context_manager.py` |

## 4. Composition Architecture

```text
                     ┌──────────────────────────────┐
                     │        PySide6 UI            │
                     │ MainWindow · Editor · Explorer│
                     │ Terminal · Git · Chat · Palette│
                     └───────────────┬──────────────┘
                                     │ Qt signals (no blocking)
                     ┌───────────────▼──────────────┐
                     │       AppState / Services     │
                     │ Config · Events · Workspace   │
                     └───┬───────────┬───────────┬──┘
                         │           │           │
              ┌──────────▼──┐  ┌─────▼─────┐  ┌──▼─────────┐
              │  AI Runtime │  │   Agent   │  │Integrations│
              │ ModelManager│  │  Runtime  │  │ Git·Shell  │
              │  Providers  │  │  Modes    │  │            │
              └──────┬──────┘  │  Tools    │  └──┬─────────┘
                     │         └─────┬─────┘     │
        ┌────────────▼───┐   ┌───────▼──────┐   │
        │ Ollama         │   │ Tool Registry │   │
        │ llama.cpp /v1  │   │ workspace-    │   │
        │ OpenAI-compat  │   │ sandboxed     │   │
        │ Anthropic      │   └───────────────┘   │
        └────────────────┘                       │
                                     ┌───────────▼─────────┐
                                     │ git CLI (subprocess) │
                                     └──────────────────────┘
```

Rules enforced:
- UI never touches the filesystem directly for mutations — it goes through `WorkspaceManager`
  or the agent tools, so every write is sandbox-checked and backed up.
- Providers are behind one protocol (`ai/base.py`), so adding a provider touches one file.
- Every agent action that mutates state passes the approval gate (`RISKY_TOOLS`).

## 5. Scope: What "Complete" Means Here

**In scope for this prototype (vertical slice):**

1. Code editor — syntax highlighting (Pygments), line numbers, find/replace, auto-indent, bracket
   matching, current-line highlight.
2. File explorer — open/create/rename/delete folders and files, ignored-directory filtering.
3. Terminal — run commands in the workspace, streaming output, stop, `cd`.
4. AI-assisted coding — streaming chat, agent loop, tool calls, approval gate, diff preview.
5. Multi-model support — Ollama, llama.cpp, OpenAI-compatible, Anthropic, OpenRouter; list and
   switch models at runtime; connection test.
6. Agent modes — Code / Plan / Ask / Debug, each with its own prompt and tool permissions.
7. Git — status, diff, log, branch; diff viewer.
8. Command palette + quick open.
9. Session persistence (SQLite) for chat history.
10. Problems panel fed by real diagnostics parsing (Python tracebacks, compiler output).

**Explicitly out of scope for the prototype** (documented as roadmap items):
- MCP client bridge
- Tree-sitter symbol index
- JetBrains/VS Code extension packaging
- Cloud sync / collaboration
- Windows ARM64 installer (Phase 10)

## 6. Integration Approach Per Component

### 6.1 Editor
`PySide6.QtGui.QSyntaxHighlighter` subclass that asks Pygments for tokens per block. Chosen over
QScintilla because **PySide6-QScintilla publishes no wheel for Python 3.13** (verified: pip
returns "no matching distribution"), and the roadmap already names Pygments as the fallback.

### 6.2 Agent loop
Reimplements Cline's plan/act separation and Kilo's mode taxonomy as a single `AgentRuntime`
with a `Mode` object controlling the system prompt and the allowed-tool set. Approval is a
`Future` resolved from the UI thread, so the loop can block without freezing Qt.

### 6.3 Model layer
`ModelManager` builds a provider from config on every call (stateless, cheap), and a
`ModelRegistry` supplies curated presets per provider so users do not have to know model IDs.
This mirrors Continue's "model roles" and OpenCode's models.dev registry, minus the network
dependency.

### 6.4 Git
Shell out to `git` with `--porcelain=v1` for status and `--no-color` for diffs. Avoids a
Python Git library dependency and exactly matches the user's own Git configuration.

### 6.5 Persistence
SQLite with a tiny hand-rolled migration runner (`PRAGMA user_version`). Sessions store the
message list as JSON, which is enough for resume and avoids an ORM.

## 7. Deliverables

| Artifact | Path |
|---|---|
| This plan | `docs/INTEGRATION_PLAN.md` |
| Attribution | `NOTICE.md` |
| Working prototype | `src/aura/**` |
| Tests | `tests/**` |
| Screenshots | `docs/screenshots/` |

## 8. Risks & Mitigations

| Risk | Mitigation |
|---|---|
| Pygments highlighting slow on very large files | Skip highlighting above 2 MB; debounce rehighlight at 120 ms |
| Approval dialog blocks agent thread | Approval resolved via `asyncio.Future` from UI thread; 300 s timeout auto-rejects |
| Local model not installed | Model picker shows "no models found" with setup hint; connection test surfaces errors |
| Shell command injection from agent | Commands require explicit approval and run inside workspace cwd |
| Windows path/symlink escape | `WorkspaceManager.resolve()` uses `Path.resolve()` + `relative_to` check |
