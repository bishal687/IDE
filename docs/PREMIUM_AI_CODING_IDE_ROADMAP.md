# KALI IDE: Project Analysis and Premium AI Coding IDE Roadmap

**Assessment date:** 2026-12-10  
**Scope:** Current Python/PySide6 source, local development workflow, tests, and current feature-status notes.

## Executive summary

KALI is a real, local-first desktop IDE with an agent runtime, workspace tools, a Kilo CLI integration, local persistence, and a useful editor/repository shell. It is a solid foundation, but it is not yet a complete premium coding-agent product. The main work is not a rewrite: it is making model failures recoverable, unifying safe agent execution, improving project context and code intelligence, and giving users a dependable review-and-rollback workflow.

The current screenshot error has two parts:

1. **The configured provider is unreachable.** This machine has no `ollama` executable on `PATH`, and `127.0.0.1:11434` is not accepting connections. This matches the default Ollama provider configuration.
2. **The UI incorrectly reported success.** The runtime converted the provider exception into ordinary text, which the chat UI treated as a successful return and displayed as **Completed**.

The second defect is fixed in this change: provider connection failures now include recovery guidance and propagate through the failed-task path. They no longer produce a success-shaped completion. The first requires a working provider: install/start Ollama and download a model, or select another configured provider/Kilo CLI. The app deliberately does not switch providers automatically.

## Current project: verified implementation

| Area | What exists now | Main evidence |
|---|---|---|
| Application | Native Windows desktop app using Python 3.11+ and PySide6; local run/reload/check scripts | [`README.md`](../README.md), [`pyproject.toml`](../pyproject.toml), [`scripts/dev.py`](../scripts/dev.py) |
| Editor | `QPlainTextEdit` tabs, Pygments highlighting when available, line numbers, find/replace, open/edit/save | [`code_editor.py`](../src/aura/ui/widgets/code_editor.py), [`editor_tabs.py`](../src/aura/ui/widgets/editor_tabs.py) |
| Project tools | Workspace-scoped list/read/write/edit/delete/search tools and command execution; file writes have local backups | [`agent_tools.py`](../src/aura/tools/agent_tools.py), [`workspace.py`](../src/aura/core/workspace.py) |
| KALI agent | Tool-call loop, Code/Plan/Ask/Debug modes, permission modes, approvals, cancellation, session storage | [`runtime.py`](../src/aura/agent/runtime.py), [`permissions.py`](../src/aura/core/permissions.py) |
| Kilo | ACP v1 structured messages/tool events and permission requests; explicitly confirmed legacy text mode for older CLIs | [`kilo_cli.py`](../src/aura/integrations/kilo_cli.py), [`chat_panel.py`](../src/aura/ui/widgets/chat_panel.py) |
| Models | Ollama, Anthropic, and OpenAI-compatible provider adapters; Ollama is the default | [`model_manager.py`](../src/aura/ai/model_manager.py), [`providers/`](../src/aura/ai/providers/) |
| Persistence | SQLite sessions, usage events, projects/checkpoints tables, and deterministic local project facts | [`db.py`](../src/aura/storage/db.py), [`project_index.py`](../src/aura/core/project_index.py) |
| IDE shell | Agent-first workspaces, explorer, search, terminal, read-only Git view, external-browser preview, settings, session history | [`main_window.py`](../src/aura/ui/main_window.py), [`KALI_FEATURE_STATUS.md`](design/KALI_FEATURE_STATUS.md) |
| Quality gate | Ruff, pytest/pytest-qt, byte compilation; no configured static type checker | [`scripts/check.py`](../scripts/check.py), [`pyproject.toml`](../pyproject.toml) |

### Important distinction: KALI Runtime versus Kilo CLI

These are separate execution paths:

- **KALI Runtime** calls the provider configured in **Tools → AI Model** and executes KALI's own workspace tools through its permission policy.
- **Kilo CLI** uses Kilo's own authentication, model configuration, and internal tools. ACP lets KALI display and answer permission requests that Kilo sends, but ACP is not an OS sandbox and does not prove that every action is mediated. Legacy `--auto` remains a separate explicit opt-in; KALI's per-command checks and backup tracking do not govern Kilo's internal tools.

Keep the distinction visible. Do not silently route a failed local-model request to Kilo or a remote provider: that could transmit project context or incur cost without informed consent.

## Connection error: recovery steps

The default provider expects Ollama at `http://127.0.0.1:11434`. In the environment checked for this report, Ollama is not installed/on `PATH`, and the default port is closed.

### Option A: run the default local model

1. Install Ollama for Windows.
2. Start the local service (`ollama serve`) if it is not already running.
3. Pull the configured default model (`ollama pull qwen2.5-coder:3b`).
4. In KALI, open **Tools → AI Model**, select Ollama, and use **Test Connection**.

### Option B: use another configured agent/provider

- Configure a reachable provider and verify it with **Test Connection** in **Tools → AI Model**; or
- Select **Kilo CLI** in the Agent selector if Kilo is installed, authenticated, and has a usable model.

Remote providers may receive prompts and project context. Choose them deliberately. KALI should continue to report the selected provider and never switch to a paid or remote model as an invisible fallback.

## Main gaps between the current foundation and a premium IDE

### P0 — Trust and reliability

1. **Provider health and recovery UX**
   - The default provider is a local service that may not be installed or running.
   - Show provider, model, endpoint, and last health result before a task starts.
   - Offer a non-blocking connection check and explain local versus remote data handling.
   - Preserve the just-added behavior: connection errors are failures, never completion.

2. **One understandable permission model**
   - KALI has supervised/trusted/advanced modes, while Kilo owns a separate permission system.
   - ACP permission requests are now visible and can be answered in KALI. Keep automatic approval off by default; Kilo actions remain outside KALI's OS sandbox and backup boundary.
   - Do not describe a working directory as a security sandbox. Shell commands may access paths beyond it.
   - Apply consistent confirmation, cancellation, and visible action history to file writes, deletes, installs, and shell commands.

3. **Credential and data controls**
   - `AISettings.api_key` is currently represented in the JSON configuration model. Move secrets to the OS credential store, redact them from errors/logs, and migrate old settings without exposing key values.
   - Make remote context sharing explicit; support project/file exclusions before sending content to a provider.
   - Keep local project memory local and exclude secrets by default.

4. **Action accountability**
   - The SQLite schema has an audit table, but code search found no calls to `Storage.log_audit`.
   - Record tool name, workspace-relative target, approval decision, duration, and result status. Redact secrets and avoid storing full sensitive file contents.
   - Keep file backups and restore actions discoverable; add a clear changed-files summary after every run.

### P1 — Reliable autonomous coding workflow

1. **Structured task lifecycle**
   - Persist task state, plan, current step, tool activity, failure reason, and completion summary.
   - Distinguish `completed`, `failed`, `cancelled`, and `waiting for approval` as first-class states.
   - Resume a failed task only when the agent/provider supports it; never represent a failed run as complete.

2. **Faster, safe tool execution**
   - Independent read-only calls returned together by the model now run concurrently, with a limit of four.
   - Batches containing writes or commands remain sequential, preserving order and existing approval behavior.
   - Next, add cancellable streaming commands so long-running checks can report progress and stop cleanly.

3. **Controlled Kilo integration**
   - The primary UI path now uses ACP v1 for streamed messages, tool events, permission requests, cancellation, and session load within the running KALI chat.
   - Older Kilo versions use the text CLI only after a per-task warning; KALI does not silently cross between ACP and legacy permission models.
   - Persist Kilo session IDs across KALI restarts, track Kilo-managed file changes, and benchmark a reusable Kilo process in later slices.

4. **Command execution that is observable and stoppable**
   - `run_command` currently uses a synchronous subprocess call with a timeout.
   - `get_command_output` and `stop_command` reference an async-command registry that is not populated by the current command runner.
   - Implement one cancellable streaming process service and route terminal and agent commands through it. Test timeouts, process-tree termination, output caps, and tool results.

5. **Diff-first editing**
   - Expand from unified approval diffs to a changed-files view, side-by-side comparison, and per-file/per-hunk accept or reject.
   - Provide restore/checkpoint actions for KALI-managed edits. Clearly label Kilo-managed changes separately until they have equivalent tracking.

### P2 — Project understanding and code intelligence

1. **Context budgeting**
   - Add token-aware context selection, bounded conversation history, and visible truncation/summarization.
   - Do not send an entire repository by default. Retrieve only relevant files and snippets for the task.

2. **Incremental indexing**
   - Current project memory is a deterministic scan of languages, top-level folders, manifests, commands, and README title. It is not a symbol index or semantic retrieval system.
   - Add file-change invalidation, ignore/exclusion controls, and indexed text/symbol search. Keep the index local and measurable.

3. **Language services**
   - The editor is a lightweight text editor, not Monaco; there is no LSP implementation, inline completion, go-to-definition, or diagnostics integration.
   - Integrate standard language servers incrementally rather than replacing the Qt shell. Start with diagnostics and go-to-definition for one supported language, then add references and completion.

### P3 — Workspace and daily-use features

- Multi-project registry and fast project switcher with per-project context and permissions.
- Read-only Git is present; add stage/commit/branch operations only with confirmation and clear diffs.
- Preview currently opens a URL in the system browser rather than embedding a browser.
- Skills, MCP, and automation are not implemented. Add them only with explicit enablement, source visibility, and the same permission/audit pipeline as built-in tools.
- Improve the terminal beyond one-shot `QProcess` commands if interactive shells, persistent sessions, and terminal resizing are product requirements.

### P4 — Product quality and maintainability

- Reconcile older aspirational documents with the real code. [`SYSTEM_ARCHITECTURE.md`](../SYSTEM_ARCHITECTURE.md) and [`PROJECT_STRUCTURE.md`](../PROJECT_STRUCTURE.md) describe planned components that are not present in `src/`; use the current source and [`KALI_FEATURE_STATUS.md`](design/KALI_FEATURE_STATUS.md) as the truth.
- Declare optional runtime packages such as Pygments accurately so a clean install does not silently lose highlighting.
- Add a lockfile and dependency vulnerability review for reproducible local installs.
- Add structured local logs, crash reports with redaction, accessibility checks, keyboard coverage, and UI tests at common window sizes.
- Preserve the local-only product constraint; packaging, cloud hosting, and CI/CD are not prerequisites for a premium local IDE.

## Recommended implementation sequence

| Phase | Deliverable | Definition of done |
|---|---|---|
| 0. Reliability | Provider status, actionable errors, explicit failed task state | Offline Ollama produces a clear recovery message and a red/failed timeline state; no fallback occurs |
| 1. Trust | OS credential storage, redaction, auditable tool decisions | Secrets never appear in logs/history; destructive and install actions follow tested policy |
| 2. Agent workflow | Task records, structured activity, cancellable streaming commands, changed-file summary | A task can read, edit/create files, run tests, be stopped, and report exact outcomes |
| 3. Kilo integration | ACP v1 structured events and permission requests (initial slice implemented) | Kilo activity is visible; permission limitations are explicit; no hidden broad auto-approval |
| 4. Context | Token budget, incremental project index, exclusions | Large projects remain within a measured context budget; excluded files never reach prompts |
| 5. Code intelligence | LSP diagnostics/navigation for an initial language | Tests demonstrate diagnostics and navigation against a local fixture project |
| 6. Workspace polish | Multi-project, enhanced Git/diff, preview, accessibility | Core workflows work without losing editor state and retain permission checks |
| 7. Extension layer | Skills, MCP, manual automation | Each extension is user-enabled, locally inspectable, permission-gated, and covered by tests |

Every phase should remain a vertical slice: implement, test, document, and keep the app runnable before moving on.

## Product principles for a premium local AI IDE

1. **The agent does useful work, but the user can see what it is doing.** Show plan, current action, changed files, commands, tests, and final outcome.
2. **Autonomy is explicit and bounded.** Read/search can be low-friction; writes and commands use a clear policy; deletes, installs, credentials, and network operations receive stronger controls.
3. **No success-shaped errors.** Provider failure, tool failure, timeout, cancellation, and test failure are different states.
4. **Local-first is not the same as private inference.** Ollama/local models can keep inference local; remote providers may receive prompts/context and must be clearly disclosed.
5. **No silent costs or provider switching.** Show the selected model, estimated/known costs, free-tier limits where known, and require an explicit provider change.
6. **Recovery is part of the feature.** Changed files, diffs, backups, checkpoints, and restore controls should be part of the normal task-completion experience.
7. **Stay lightweight.** Keep Python/PySide6 unless measured product needs justify a different editor/runtime. Avoid adding large dependencies for features that can be delivered through local services.
8. **Original product identity.** Use Qoder/Devin only as workflow references; do not copy proprietary branding, assets, or source.

## Verification gates

- **Offline provider test:** connection refused, timeout, HTTP error, invalid model, and missing credentials all produce actionable failures.
- **Task-state test:** no failed provider/tool/test path can emit a Completed state.
- **Permission tests:** supervised/trusted/advanced behavior is table-driven; Kilo ACP decisions are handled separately, and legacy `--auto` remains an explicit opt-in.
- **Filesystem tests:** path traversal, symlink escape, backups, restore, dirty-editor protection, and external file reload are covered.
- **Process tests:** command output streams, timeout/cancel reliably stops the process, and output size is bounded.
- **Context/privacy tests:** excluded/secret files do not enter prompts, history, or logs; remote sharing is explicit.
- **UI tests:** empty state, task running, approval pending, failure, cancellation, changed-files summary, and recovery are exercised.
- **Release-quality local gate:** `python scripts/check.py` passes on a clean environment; manual live-provider tests are labelled separately from mocked tests.

## Evidence and known limitations

- The current source/status reference is [`KALI_FEATURE_STATUS.md`](design/KALI_FEATURE_STATUS.md); older audit documents contain earlier counts and may describe already-completed or aspirational work.
- Runtime dependencies are intentionally small: PySide6, Pydantic, platformdirs, and httpx; developer checks use pytest, pytest-qt, Ruff, and watchfiles.
- The default Ollama endpoint was probed locally for this assessment: the `ollama` command was not found and TCP port 11434 was unreachable.
- The installed Kilo CLI help documents `kilo run --auto`; the application does not verify Kilo account authentication or perform a live model request during automated tests.
- No live model request was made for this assessment. All connection/error behavior is verified with local tests, not by sending project data to a provider.

## Kilo runtime integration audit and ACP feasibility

**Audit scope:** Existing KALI-to-Kilo boundary, installed CLI, Kilo upstream `v7.8.12`, and ACP v1. This is the first runtime-upgrade slice, not an audit of every reference repository in the broader IDE plan.

### Findings

| Area | Finding |
|---|---|
| Current KALI adapter at audit time | `KiloCLI` started a fresh `kilo run` process per task, streamed merged terminal text, and did not retain a Kilo session ID or structured tool events. KALI's own backup service did not cover Kilo's internal tools. |
| Installed baseline | Kilo `7.8.12` is installed. Its `kilo acp` command is documented as an ACP server. `kilo run` also advertises JSON events, explicit session IDs, model selection, and opt-in `--auto`; `kilo serve` and `kilo daemon` provide separate reusable-server entry points. |
| Windows launch | Python resolves the npm installation to `kilo.CMD`. Launching that batch shim directly with `subprocess` is not reliable for piped ACP stdio. The paired PowerShell shim can report a version, but did not relay the bidirectional ACP stream in the local probe. Invoking the npm package's Node entry point directly did relay it. |
| ACP support | The upstream `v7.8.12` `acp` command uses Kilo's ACP SDK and newline-delimited JSON-RPC. Its source includes ACP lifecycle tests. Local probe completed `initialize`, `session/new`, and `session/load`; Kilo reported protocol v1, `loadSession: true`, session close/fork/list/resume capabilities, and its login authentication method. |
| Structured events | ACP `session/update` supports streamed messages, tool calls/updates, and plans. Kilo can also request permission through ACP. The local probe did not submit a prompt, execute a tool, or verify a live provider response. |
| Permission boundary | ACP permission requests can be shown and answered by KALI, but ACP is not an OS sandbox. Kilo still runs with the permissions of its process, and its internal tools are not KALI tools. No unified or complete mediation claim is warranted. |
| Upstream compatibility | Kilo upstream is MIT-licensed. Treat `v7.8.12` as the observed compatibility baseline only; KALI will not install, pin, or replace the user's Kilo binary. Re-check protocol capabilities against the installed version and preserve the existing CLI runner as a deliberate fallback. |

### Selected integration method

Use ACP v1 for the primary Kilo conversation path because the installed version's protocol handshake and session load were verified, and ACP supplies typed session updates and permission requests without parsing terminal prose. The Stage 1 vertical slice now persists project-scoped session metadata, reuses its ACP process for the chat panel, and asks before using the legacy `kilo run` fallback when ACP is unavailable. It does not duplicate Kilo conversation content or provide Kilo file-change rollback.

### Implemented after the audit

- The Stage 1 ACP adapter now has a shared Windows npm-shim/Node launcher, a threaded JSON-RPC transport, and a capability-aware ACP v1 client. One ACP process is reused by the chat panel and shut down with the application; persistent daemon management remains out of scope.
- The chat panel runs discovery and ACP work outside the Qt GUI thread, displays ACP runtime/auth/session status, streams structured events, handles prompt cancellation, and asks before using the legacy text runner when ACP is unavailable.
- ACP permission choices are presented to the user and audited against the current KALI session. Auto-approval remains opt-in and limited to `allow_once`; Kilo activity is not claimed to be sandboxed or fully mediated.
- SQLite schema v4 stores project-scoped Kilo session metadata and supports reopening via `session/load`. It does not duplicate Kilo conversation content.
- Only `end_turn` is treated as successful completion. Initialization does not establish authentication; the installed Kilo version exposes no ACP authentication-status capability, so KALI reports the status as unknown.
- Mock tests cover Windows Node/package discovery, transport framing/concurrency/timeouts/errors, capabilities, lifecycle, tool/plan/permission events, storage, and GUI responsiveness. The legacy `kilo run` fallback remains separately tested.
- Actual Kilo `7.8.12` ACP initialize/new/load/list/close was verified with `KILO_DB=:memory:` and no prompt. The latest run measured spawn/initialize/session-new/session-load/shutdown times of 0.052/4.948/2.358/0.013/1.047 seconds; the process exited with code 0. A two-second idle sample measured 38,109,184 bytes working set and 0.03125 seconds CPU delta. No live model call, first-event latency, or live cancellation latency is claimed. KALI does not track or roll back Kilo file changes.

### Sources checked

- [Kilo CLI runtime architecture](https://kilo.ai/docs/contributing/architecture/cli-runtime)
- [Kilo v7.8.12 ACP command source](https://github.com/Kilo-Org/kilocode/blob/v7.8.12/packages/opencode/src/cli/cmd/acp.ts)
- [Kilo v7.8.12 ACP service source](https://github.com/Kilo-Org/kilocode/blob/v7.8.12/packages/opencode/src/acp/service.ts)
- [ACP v1 overview](https://agentclientprotocol.com/protocol/v1/overview)
- [ACP transports](https://agentclientprotocol.com/protocol/v1/transports)
- [ACP session setup](https://agentclientprotocol.com/protocol/v1/session-setup)
- [ACP tool calls and permission requests](https://agentclientprotocol.com/protocol/v1/tool-calls)
- [ACP security considerations](https://agentclientprotocol.com/protocol/v1/security)
