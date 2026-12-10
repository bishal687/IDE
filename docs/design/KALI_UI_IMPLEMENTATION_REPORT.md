# KALI IDE — UI Transformation Report

Date: 2026-12-10. Scope: the desktop UI in `src/aura/ui/`. This is a real
PySide6 application, not a web frontend. There are no routes and no React/TS.

## 1. Audited surfaces

| Surface | File | State found |
|---|---|---|
| Application shell / docks | `ui/main_window.py` | 6 docks always open (explorer, search, terminal, output, git, agent), menus, status bar |
| Agent workspace | `ui/widgets/chat_panel.py` | Streaming chat, modes, approval dialog, tool activity lines |
| Editor | `ui/widgets/code_editor.py`, `editor_tabs.py` | QPlainTextEdit + Pygments, line numbers, find/replace, tabs |
| Repository | `ui/widgets/project_explorer.py` | QFileSystemModel tree, filter, context menu file ops |
| Search | `ui/widgets/search_panel.py` | Workspace text search |
| Terminal | `ui/widgets/terminal_panel.py` | QProcess shell, stop, cd, output stream |
| Git | `ui/widgets/git_panel.py` | Status tree + diff view |
| Output / problems | `ui/widgets/output_panel.py` | Log + problems table |
| Model picker | `ui/dialogs/model_dialog.py` | Provider, base URL, key, presets, connection test |
| Settings | `ui/widgets/settings_workspace.py` | General, editor, terminal, AI/usage, agent safety |
| Approval | `ui/dialogs/approval_dialog.py` | Diff review for risky tools |
| Command palette | `ui/widgets/command_palette.py` | Fuzzy commands + quick open |
| Theme | `ui/theme/dark.py` | One hardcoded dark stylesheet, colours repeated in widgets |

## 2. Problems found

1. One theme only. No light or system option; many widgets hardcoded hex colours,
   so a switch would have broken contrast.
2. Every panel visible on start, so the agent was one of six equal panes.
3. No keyboard path to the agent, editor or repository.
4. Branding said AURA IDE; no icon, no tagline.
5. Status bar showed tokens and cost, but not the active model or project.

## 3. What changed (Qoder/Devin-inspired shell)

- **Top header**: KALI mark and wordmark, project selector with recent projects,
  search field that opens the command palette, agent mode chip, model chip,
  theme button, settings button and avatar.
- **Left navigation rail**: Agent, Editor, Repo, Terminal, Git, Preview, Settings.
  Each button shows or focuses a real panel; there are no dead entries.
- **Agent workspace on the left**: task card with status chip and elapsed time,
  streaming transcript, inline approval card (Approve / Deny) and composer.
- **Live execution timeline**: a new right-hand panel. It is driven by real agent
  events (`activity` signal): task submitted, status changes, tool calls, tool
  results, approval waits, completion or failure. No invented progress.
- **Preview panel**: says clearly that this PySide6 build has no
  `QtWebEngineWidgets`, so no page can render inside KALI. It offers the real
  actions it can do: open a URL in your browser and re-check the runtime.
- **Approvals**: replaced the modal diff dialog with an inline card, so the agent
  thread no longer blocks the whole window. This also fixes a crash where a
  string was passed to the dialog as if it were a dict.

## 3b. Later polish

- **Design tokens**: `ui/theme/tokens.py` now owns colours, spacing, radius and
  motion for dark and light. `ui/theme/dark.py` re-exports `DARK_QSS` built from
  those tokens for compatibility.
- **Theme switching**: View → Theme → Dark / Light / System. `system` reads the
  Qt palette lightness. The choice is saved in config and applied at startup.
- **Widget theming**: editor (gutter, current line, selection), syntax colours,
  terminal, git panel, chat transcript and find bar all re-read tokens through
  `apply_theme()`; open editors update immediately.
- **Agent-first shell**: explorer, search, terminal, output and git docks start
  hidden. The agent dock sits on the right; the editor keeps the centre.
- **Navigation**: `Ctrl+Shift+A` agent, `Ctrl+E` editor, `Ctrl+Shift+E`
  repository, ``Ctrl+` `` terminal toggle.
- **Branding**: window title, About dialog, agent panel and status bar use KALI
  and the tagline. A KALI mark ships at `ui/assets/kali.svg`; the app icon loads
  it when the Qt SVG plugin is present.
- **Status bar**: project name and `provider:model` are now visible.
- **Package metadata**: project name `kali-ide` v0.2.0 with a `kali` entry point;
  `aura-ide` is kept as an alias.
- **Settings workspace**: settings now open as a central workspace with category
  navigation. Editor, terminal, theme, model temperature, usage budget, and agent
  permission settings are saved and applied; model connection testing stays in the
  dedicated model picker. Unused minimap, streaming, and context-length controls
  were removed.

## 4. Compatibility

- Import package stays `aura`.
- Data folder stays `%APPDATA%\AURA_IDE` / `%LOCALAPPDATA%\AURA_IDE`, so current
  settings, sessions and usage history are untouched.
- Storage schema and agent runtime are unchanged.

## 5. Not implemented

These parts of the requested scope need services or dependencies that do not
exist in this repository. They are not faked in the UI.

| Requested | Status | Reason |
|---|---|---|
| Live web preview / embedded browser | Not implemented | PySide6 here has no `QtWebEngineWidgets`; adding it is a new dependency and a separate decision |
| Automation engine, workflow builder, scheduler | Not implemented | No automation service exists in the codebase |
| Multi-agent orchestration (Cline, Roo, OpenCode) | Not implemented | Only one provider-agnostic agent runtime exists; no adapter layer yet |
| Task history, project registry, checkpoints UI | Not implemented | Storage has usage and sessions only; no task table or checkpoint store |
| Images in the composer, vision input | Not implemented | Agent runtime does not send images |
| Full type checking gate | Not available | No static type checker configured; runtime checks are lint, tests, compile |

## 6. Verification

- `python -m ruff check .` — all checks passed.
- `python -m pytest` — 90 passed, 2 skipped (includes new theme tests).
- `python -m ruff check .` — all checks passed.
- `python -m pytest` — 90 passed, 2 skipped.
- Window screenshots captured and reviewed for dark and light themes. Both show
  the header, rail, agent column, timeline, preview notice and editor.
- Not verified: an actual agent run in this new layout (no model is configured in
  this environment), theme switching by clicking inside a live session, other
  window sizes, and dialogs after the restyle.
