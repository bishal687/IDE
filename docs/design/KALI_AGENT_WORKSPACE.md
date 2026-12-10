# KALI — Agent workspace: local permissions, review and recovery

Date: 2026-12-10. This stage builds on Prompts 01–02. It adds real local
permission modes, inline edit review and task-level file recovery.

## Permission modes

The header pill is now a working menu. The mode is saved in `config.json` under
`approval.mode` and applied to the runtime immediately.

| Mode | Runs without asking | Still asks |
|---|---|---|
| Supervised | read, list, search, file info | every write, edit, delete and command |
| Trusted (default) | reads, edits, file creation, normal commands (tests, lint, builds) | deletes, installs, privileged commands, blocked patterns |
| Advanced | every tool | blocked command patterns |

The policy lives in `src/aura/core/permissions.py`. The runtime checks it before
each tool call. Workspace scoping, timeouts and command restrictions are still
enforced by the tool layer.

The runtime API default is `supervised`, so code that calls `AgentRuntime`
directly keeps the safe behaviour. The application passes the saved mode; the
initial default is `trusted`.

## Inline edit review

When a write or edit needs approval, the card shows a unified diff built from the
runtime's real before and after text. Added lines are green, removed lines red,
hunk headers blue. No diff is shown when the tool does not change text.

## Task summary and recovery

- The runtime records each file the task created, modified or deleted.
- After a run, the agent panel shows a compact result card: file counts and the
  paths.
- `Restore backups` asks for confirmation, then copies the pre-task backup files
  back and removes files the task created.
- Backups are the existing `.aura/backups` copies. They are per file and stay on
  disk, so recovery does not depend on a running process.

The result card reports only what the tool layer returned. It does not claim
tests passed or tasks verified; those results appear as tool output.

## Composer and stopped state

- `Ctrl+Enter` in the task composer starts the task.
- A cancelled task now ends as `Stopped`, not `Completed`.

## Verification

- `python scripts/check.py`: lint, 108 passed / 2 skipped tests, compile.
- New tests cover every permission mode, install and blocked-command detection,
  diff line kinds, trusted auto-write, delete approval, and file restore.
- Dark screenshot checked: the header shows `Ready` and `Trusted Mode`, and the
  saved mode matches the runtime mode.
- No real model task was run in this environment; the model path needs a local
  provider or key.

## Not done in this batch

- Multi-project registry UI, repository indexing, symbol search.
- Side-by-side diff, per-hunk accept/reject.
- Persistent checkpoint history in the database (the `checkpoints` table exists
  but is not used yet; recovery uses file backups).
- Browser preview remains unavailable: this PySide6 build has no QtWebEngine.
