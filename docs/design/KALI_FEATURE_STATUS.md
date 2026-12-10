# KALI — Feature status and build order

Checked against the code on 2026-12-10. Status is what the code does, not what a
plan says. Each item says where the proof is.

## Built and working

| Area | Status | Proof |
|---|---|---|
| Editor, tabs, find/replace, project explorer, file search | Done | `ui/widgets/code_editor.py`, `editor_tabs.py`, `project_explorer.py`, `search_panel.py` |
| Terminal shell | Multi-tab supervised command console; no PTY or persistent interactive shell | `core/process_supervisor.py`, `ui/widgets/terminal_panel.py`; per-tab cwd and output, cancellation, bounded process output |
| Streaming agent commands | Done | `core/streaming_command.py` and `tools/agent_tools.py` stream output, enforce output limits/timeouts, and cancel process trees |
| Git read | Done | `integrations/git.py`, `ui/widgets/git_panel.py`; status, branch, diff |
| Agent runtime with tools, modes, approvals | Done | `agent/runtime.py`, `core/permissions.py`, `tools/agent_tools.py`; batches of independent read-only calls run concurrently (up to four), while mixed or mutating calls remain ordered |
| Provider failure reporting | Done | `ai/model_manager.py`, `agent/runtime.py`; connection errors include recovery guidance and mark tasks failed |
| Kilo coding agent | ACP v1 structured path; explicit legacy fallback | `integrations/kilo_process.py`, `integrations/acp_transport.py`, `integrations/kilo_acp.py`, `integrations/kilo_cli.py`, `ui/widgets/chat_panel.py`; Windows Node/npm discovery, async JSON-RPC, capability-aware sessions, structured events, project-scoped SQLite metadata, per-action permission audit, cancellation, project-local Ollama model config and discovery, and explicit legacy fallback |
| Kilo file changes | Done, file-level review | `core/change_tracker.py`, `ui/widgets/changes_panel.py`; filesystem reconciliation, checkpoints, diffs, and conflict-checked accept/reject |
| Token usage and cost | Done | `ai/usage_tracker.py`, `storage/db.py` usage table |
| Project memory (local scan) | Done | `core/project_index.py`; skips secrets; SQLite facts |
| Session history (save, list, open, delete) | Done | `storage/db.py`, `ui/dialogs/history_dialog.py`; restore into the chat |
| Settings workspace | Done | `ui/widgets/settings_workspace.py`; preferences are applied and persisted, inert settings removed |
| Preview | Partial | Opens the URL in the system browser; no embedded browser |
| Diff view | Partial | Unified diff in the approval dialog; no per-hunk accept |

## Missing, in build order

### Kilo follow-ups

- Keep auditing Kilo permission coverage: ACP requests are not an OS sandbox, and actions that Kilo does not request remain Kilo-owned.
- Benchmark long-running ACP sessions and reconnect behavior before claiming performance gains; persistent daemon management remains out of scope.

1. **Local skills** — `~/.aura/skills/<name>/SKILL.md` and
   `<project>/.aura/skills/`; list, preview, and inject the selected skill.
2. **MCP client** — stdio JSON-RPC servers from a config file; tools go through
   the same approval policy; never auto-start an unapproved server.
3. **Automation** — saved local task definitions with an explicit Run button;
   no background scheduler without user consent.
4. **Multi-project** — registry, switcher, per-project instructions, scoped
   writes, cross-project search.
5. **Code intelligence** — symbol index, go-to-definition, find references.
6. **Diff upgrade** — side-by-side and per-hunk accept/reject.
7. **Git writes** — stage, commit, branch, with confirmation.
8. **Marketplace** — needs a real catalog and install path; not started.
9. **Installer and updates** — out of scope until packaging is requested.
10. **Crash log and update feed** — not started.

## Rules for every step

- One feature per step, with tests and a green `python scripts/check.py`.
- No fake data, no placeholder buttons, no settings that do nothing.
- Secrets never enter the database, logs, or prompt text.
- Every new tool respects the permission mode.
