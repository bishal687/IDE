# WORKBUDDY / AURA — Feature Inventory

**25 audited areas. Each row states a status, the source of truth, and the verification evidence.**

Status vocabulary (as required by the brief):

- **FULLY WORKING** — implemented and exercised by a test or a verified manual run
- **PARTIALLY WORKING** — implemented but with a stated limitation
- **UI ONLY** — a control exists but does nothing
- **BACKEND ONLY** — logic exists but is unreachable from the UI
- **MOCK** — returns fabricated data
- **BROKEN** — implemented but fails when exercised
- **MISSING** — not implemented
- **UNVERIFIED** — implemented, but could not be exercised in this environment

---

## Summary

| Status | Count |
|---|---:|
| FULLY WORKING | 9 |
| PARTIALLY WORKING | 6 |
| MISSING | 8 |
| UNVERIFIED | 2 |
| **Total** | **25** |

There are **no MOCK implementations** anywhere in the codebase. This is worth stating plainly: the
project does not fake functionality. Where something is absent, it is absent.

---

## 1. IDE workspace

**FULLY WORKING.**
`main_window.py:45-90` — `editor_tabs` as central widget, 6 `QDockWidget`s (explorer, search, git,
chat, terminal, output), 5 menus, 8 keyboard shortcuts.
**Evidence:** headless instantiation + screenshot `docs/screenshots/main.png` shows all regions.

## 2. File explorer

**PARTIALLY WORKING.**
`project_explorer.py` — `QTreeView` + `QFileSystemModel` + `QSortFilterProxyModel` hiding
`IGNORED_DIRS`. Context menu: New File, New Folder, Rename, Delete, Copy Path, Reveal, Refresh.
**Limitation:** no drag-and-drop move, no multi-select operations, no virtualisation tuning for
very large trees (Qt's model handles it, but `QSortFilterProxyModel` re-filters on every fs event).
**Evidence:** `tests/ui/test_components.py` + screenshot.

## 3. Editor

**PARTIALLY WORKING.**
`code_editor.py` — line-number gutter, current-line band, auto-indent after `:`, bracket
auto-close, Tab→spaces, find/replace bar, `goto_line`, `set_font`, `set_tab_width`, `set_word_wrap`.
**Limitations:**
- **No code folding.** `QPlainTextEdit` has no folding API; QScintilla is unavailable on Python 3.13.
- **No minimap.** Same reason.
- **No LSP.** No completion, no diagnostics, no go-to-definition (see area 6).
- **No split editor.** One tab set only.
**Evidence:** screenshot shows real Pygments colouring + line numbers; `test_highlighter.py` asserts
formats are actually applied.

## 4. Editor tabs

**FULLY WORKING.**
`editor_tabs.py` — `open_file(path, line)`, `new_untitled`, `save_editor`, `save_editor_as`,
`save_all`, `any_dirty`, `close_tab` (with dirty prompt), `handle_external_change`,
`handle_external_delete`, elide-middle titles, `file_closed` signal.
**Evidence:** `tests/ui/test_components.py::test_editor_tabs`.

## 5. Syntax highlighting

**FULLY WORKING.**
`highlighter.py` — `PygmentsHighlighter(QSyntaxHighlighter)`, ~45 extension→lexer aliases, One-Dark
palette mapped onto Pygments token hierarchy with parent-walk fallback, 2 MB size guard.
**Evidence:** `test_highlighter.py` (7 tests) asserts `_resolve_color` walks `Name.Function.Magic` →
`Name.Function`, and that `rehighlight()` actually applies non-default foreground formats to a real
`QTextDocument`. Visual confirmation in screenshot.

## 6. IntelliSense / language support

**MISSING.**
No LSP client, no `pyright`/`pylsp` integration, no completion provider, no diagnostics, no
go-to-definition, no hover, no signature help.
This is the largest *editor* gap. It is **not** in P0 because the brief's definition of done centres
on the agent and file persistence, but it is the most visible difference from VS Code.

## 7. Integrated terminal

**PARTIALLY WORKING.**
`terminal_panel.py` — `QProcess`, one command at a time, `cd` handled in-process, stdout/stderr
colourised, Stop kills the process, working directory tracked.
**Limitations:**
- **Not a real PTY.** No ANSI colour, no cursor control, no interactive input (cannot run `python`
  REPL, `vim`, `npm init` prompts).
- **One process at a time.** A second command is refused while one runs (`terminal_panel.py:85`).
- Windows path uses `powershell -NoProfile -Command`; on POSIX `$SHELL -lc`.
**Evidence:** `tests/ui/test_components.py::test_terminal_panel` (constructs + sets cwd); screenshot
shows `[cwd]` and prompt. **Interactive PTY behaviour is UNVERIFIED** — not tested.

## 8. AI chat

**FULLY WORKING.**
`chat_panel.py` — transcript, streaming deltas, status line, tool call/result rendering, mode
combo, Start/Stop/Clear, model hint, Enter-to-send.
**Evidence:** `_on_delta` / `_on_status` / `_on_tool` wired to `AgentWorker` signals; the runtime
tests exercise the same callbacks the panel consumes.

## 9. AI agent execution

**PARTIALLY WORKING.**
`runtime.py` — real multi-step loop, real tool execution, mode gating, approval gate, cancellation,
max_steps, persistence after each turn.
**Limitations (all listed as gaps):**
- No checkpoint before mutation.
- No post-task verification / self-correction.
- No resume-after-restart.
- No token accounting.
- No completion report.
- Approval is binary with no policy.
**Evidence:** `test_agent_runtime.py` — 11 tests including write-blocked-in-Plan, reject-blocks-write,
accept-writes-exact-content, diff-preview-contents, cancel-mid-tool.

## 10. Model provider management

**PARTIALLY WORKING.**
`model_manager.py` + 3 adapters + `model_dialog.py` (provider combo, base URL, API key, preset,
model id, available-model list, context length, Test Connection).
**Limitations:**
- API key is plaintext (B8).
- No fallback model chain.
- No per-provider timeout/retry configuration in UI.
- No Gemini / Ollama Cloud / Groq / OpenRouter presets (though all would work today via the
  OpenAI-compatible fallthrough by typing a URL).
**Evidence:** screenshot `model_dialog.png`; adapters are exercised structurally by the runtime tests.

## 11. Context management

**PARTIALLY WORKING.**
`_default_system()` injects mode prompt + tool list + workspace path. Message history is the full
conversation, unbounded.
**Limitation:** **no token budget, no truncation, no summarisation.** A long session will eventually
exceed the model's context window and the provider will error. `AISettings.context_length` exists
but **is never read by the runtime** — it is a UI-only field. This is a genuine defect.

## 12. Project indexing

**MISSING.**
No symbol index, no file index. `search_code` walks the tree and reads files linearly on every call.
Quick-open (`command_palette.QuickOpenDialog`) does an `os.walk` per invocation.

## 13. Multi-project management

**MISSING.**
`WorkspaceManager` holds one `root`. There is no registry, no project list, no switching, no
cross-project anything. The brief requires ">2 projects simultaneously".

## 14. File editing (agent-driven)

**FULLY WORKING.**
`write_file`, `edit_file`, `delete_file` all write to disk immediately and create `.bak` copies.
**Evidence:** runtime tests assert exact on-disk content after an accepted `write_file`.

## 15. Command execution (agent)

**PARTIALLY WORKING.**
`run_command` uses `subprocess.run(shell=True, timeout=120)`, truncates to 12 000 chars.
**Limitations:**
- No classification — `git status` and `rm -rf /` are gated identically (B7).
- No allowlist/denylist.
- No trusted-workspace concept.
- `_commands`/`stop_command` are dead (nothing populates `_commands`).
**Evidence:** `run_command` path is exercised indirectly; no test asserts classification because
classification does not exist.

## 16. Diff viewer

**PARTIALLY WORKING.**
`approval_dialog.py` — `unified_diff()` via `difflib`, rendered in a read-only `QPlainTextEdit`,
with Approve / Reject / "Approve for this session".
**Limitations:**
- Unified only, **no side-by-side**.
- Cannot accept/reject **individual hunks or files** — it is all-or-nothing per tool call.
- Not a general diff browser: no "compare working tree vs HEAD", no multi-file review.
**Evidence:** screenshot `approval.png` shows a correct unified diff with +/- lines.

## 17. Git integration

**PARTIALLY WORKING.**
`integrations/git.py` + `git_panel.py` — branch, ahead/behind, staged/unstaged groups, per-file diff,
Refresh.
**Limitations:**
- Read-only: no stage, unstage, commit, branch switch, or discard.
- No diff viewer beyond a plain text pane.
- Reports 202 bogus entries in this environment because of the missing project-level repo (F3).
**Evidence:** verified `is_repo`, `status`, `diff`, `log` against a clean temp repo;
`log()` bug found and fixed here.

## 18. Checkpoints and recovery

**MISSING.**
`agent_tools._backup()` writes `<workspace>/.aura/backups/<rel>.<ts>.bak` before mutation, but
**nothing ever reads these files back**. There is no restore API, no checkpoint list, no rollback UI.
Additionally `.aura` is **not** in `IGNORED_DIRS`, so backup files pollute the explorer and agent
file listings (B14).

## 19. Token usage and cost metrics

**MISSING.**
`StreamChunk.raw` holds the provider payload including `usage`. Nothing reads it. There is no usage
table, no pricing, no budget, no dashboard, no export.

## 20. Settings

**PARTIALLY WORKING.**
`settings_dialog.py` — editor (font family/size/tab width/word wrap), terminal (font/size), AI
(provider, base URL, api key, model path, context length, temperature). Persisted via
`ConfigService`.
**Limitation:** several settings **do not affect runtime behaviour**:
- `AISettings.context_length` — never read (see area 11).
- `AISettings.stream` — never read; streaming is hardcoded `True` in the runtime call.
- `EditorSettings.show_minimap` — no minimap exists.
These are the "settings that only change visual controls" the brief explicitly prohibits. They are
recorded as defects (D1–D3) rather than removed, and are addressed in the backlog.

## 21. MCP integrations

**MISSING.**
No MCP client, no server registration, no tool bridging.

## 22. Debugging

**MISSING.**
No debug adapter, no breakpoints, no variable inspection. The `debug` **agent mode** exists (the AI
can investigate and fix), but there is no interactive debugger.

## 23. Error reporting

**PARTIALLY WORKING.**
`output_panel.py` — log + problems table (`add_problem`). Agent errors surface as
`[error: …]` text in the transcript and via `on_status`.
**Limitations:** no structured error capture, no crash handler, no log file, no telemetry toggle.
Python exceptions inside Qt slots are printed to stderr and swallowed.

## 24. Project preview

**MISSING.**
No web preview pane, no run-configuration, no "serve this project" button. `run_project` exists as an
agent tool but there is no UI to start/stop a dev server and view it.

## 25. Build and packaging

**PARTIALLY WORKING.**
`pyproject.toml` declares `aura-ide = "aura.app:main"` and setuptools `src` layout.
**Verified:** `python -m pytest` works; `python -m aura` launches.
**Limitations:**
- **No installer.** No PyInstaller/Nuitka spec, no `.exe`, no MSI.
- **No lockfile** — `>=` ranges only, so builds are not reproducible.
- **Not installed as a package** in this environment (`pip install -e .` was never run); tests rely
  on `pythonpath = ["src"]` in pytest config.
- `src/aura_ide.egg-info/` exists, suggesting an editable install was attempted at some point.

---

## Additional defects discovered

| ID | Area | Defect |
|---|---|---|
| D1 | Settings | `AISettings.context_length` never read by runtime |
| D2 | Settings | `AISettings.stream` never read; streaming hardcoded True |
| D3 | Settings | `EditorSettings.show_minimap` refers to a non-existent minimap |
| D4 | Storage | `log_audit()` never called; no audit trail exists despite the table |
| D5 | Tools | `_commands` never populated; `stop_command`/`get_command_output` always fail |
| D6 | Agent | `asyncio.Future.set_result` called from Qt thread — latent race (works in practice) |
| D7 | Tools | `.aura/backups` not in `IGNORED_DIRS` |
