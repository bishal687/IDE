# WORKBUDDY / AURA — Prioritized Implementation Backlog

**Ranked by impact on reaching a fully working, production-ready AI IDE.**
Derived from `WORKBUDDY_FUNCTIONAL_GAP_ANALYSIS.md`. Each item carries priority, impact, current
status, rationale, dependencies, implementation plan, acceptance criteria, and verification method.

**Impact scale:** 10 = blocks production use; 7–9 = blocks a headline requirement; 4–6 = significant
capability gap; 1–3 = polish.

---

## Priority framework

| Tier | Meaning |
|---|---|
| **P0** | The app cannot be trusted with a real repository until this is done |
| **P1** | Required to satisfy the brief's IDE and multi-project requirements |
| **P2** | The differentiating AI capability layer |
| **P3** | Production hardening |
| **P4** | Polish, packaging, maintenance |

---

# P0 — Critical

## P0-1 · Token usage and cost accounting

**Impact 10 · Status: MISSING · Dependencies: none**

**Rationale.** Every provider response already contains usage data and the app discards it. This is
the highest value-per-line item in the entire backlog: ~200 lines of code turns an unaccountable
agent into a budgeted one, and three later items (per-project attribution, context budgeting,
fallback cost comparison) are blocked on it.

**Plan.**
1. `ai/usage.py` — `UsageRecord` dataclass (`provider`, `model`, `input_tokens`, `output_tokens`,
   `cached_tokens`, `reasoning_tokens`, `source: Literal["provider","estimated"]`).
2. Parse usage from each provider's `raw` payload:
   - OpenAI-compatible: `raw["usage"]["prompt_tokens"|"completion_tokens"|"prompt_tokens_details.cached_tokens"]`
   - Ollama: `raw["prompt_eval_count"]`, `raw["eval_count"]`
   - Anthropic: `raw["usage"]["input_tokens"|"output_tokens"|"cache_read_input_tokens"]`
3. `ai/pricing.py` — per-model USD-per-million-token table with `estimate_cost()`; returns `None`
   when the model is unknown so the UI can say "cost unavailable" rather than invent a number.
4. Storage migration v2: `usage_events` table + indexes on `(session_id)`, `(created_at)`,
   `(project_id)`.
5. `UsageTracker` wraps `ModelManager.chat()`, accumulates per-turn usage, writes one row per
   request, exposes `session_total()`, `today()`, `by_model()`, `by_project()`.
6. Budget thresholds in config; `AgentRuntime` emits a warning status when a session crosses it.

**Acceptance criteria.**
- A completed agent run produces ≥1 `usage_events` row with non-null `input_tokens`/`output_tokens`.
- Totals for a session equal the sum of its rows.
- A model with no pricing entry yields `estimated_cost = NULL` and the UI shows "—", never `$0.00`.
- `source` is `"provider"` when the provider supplied counts, `"estimated"` only when it did not.
- Existing 50 tests still pass.

**Verification.** Unit tests against recorded provider payloads (no network); DB round-trip test;
assert an unknown model does not fabricate cost.

---

## P0-2 · Command approval policy engine

**Impact 10 · Status: MISSING · Dependencies: P0-1 (for audit attribution)**

**Rationale.** This is what makes "fully automated" safe enough to ship. Today `git status` and
`rm -rf /` receive an identical modal. Without classification the app can only be used in
always-ask mode, which contradicts the brief.

**Plan.**
1. `agent/policy.py`:
   - `CommandClass` enum: `READ_ONLY`, `WRITE_LOCAL`, `NETWORK`, `DESTRUCTIVE`, `BLOCKED`.
   - `classify_command(cmd: str) -> CommandClass` — tokenised analysis, not a single regex:
     - `BLOCKED`: `rm -rf /`, `rm -rf ~`, `mkfs`, `dd of=/dev/`, `format`, `del /f /s /q C:\`,
       fork bombs, `curl … | sh`, `wget … | bash`, writes to `$HOME/.ssh`, `$HOME/.aws`.
     - `DESTRUCTIVE`: `rm -r`, `git reset --hard`, `git clean -fd`, `git push --force`,
       `drop table`, `truncate`, `shutil.rmtree` equivalents.
     - `NETWORK`: `curl`, `wget`, `pip install`, `npm install`, `git push/pull/fetch`.
     - `WRITE_LOCAL`: `git add/commit`, `mkdir`, `touch`, `mv`, `cp`, formatters.
     - `READ_ONLY`: `git status/log/diff`, `ls`, `cat`, `pwd`, `python -m pytest`, `ruff`.
   - `ApprovalDecision` dataclass: `allow | ask | deny`, `reason`, `matched_rule`.
2. `ApprovalPolicy` with modes: `ALWAYS_ASK`, `AUTO_TRUSTED`, `AUTO_WORKSPACE`, `DENY_UNTRUSTED`.
3. Workspace trust: a project is trusted only after an explicit user action; trust is per-project
   path, stored in config.
4. Allowlist / denylist: user-editable glob patterns, denylist always wins.
5. Secret redaction: scrub `sk-…`, `ghp_…`, `AKIA…`, `Bearer …` from command strings, tool results,
   and audit rows.
6. Write every decision to `audit_log` with `approved`, `decision`, `matched_rule`.
7. `AgentRuntime` consults the policy before the modal; `deny` short-circuits with a clear message.

**Acceptance criteria.**
- `git status` → `READ_ONLY`, allowed without a prompt in `AUTO_TRUSTED` on a trusted workspace.
- `rm -rf /` → `BLOCKED`, denied in **every** mode including `AUTO_WORKSPACE`.
- `rm -rf node_modules` → `DESTRUCTIVE`, always asks unless explicitly allowlisted.
- A denylist entry beats an allowlist entry.
- Every executed command has exactly one `audit_log` row.
- Secrets in a command never appear in `audit_log`.

**Verification.** Table-driven tests over ~40 command strings asserting class + decision; test that
`AUTO_WORKSPACE` still denies `BLOCKED`; test redaction on a fake key.

---

## P0-3 · Checkpoints and rollback

**Impact 9 · Status: MISSING · Dependencies: none (must not depend on git — see audit F3)**

**Rationale.** An agent with no undo cannot be pointed at a real repo. `.bak` files already exist but
nothing restores them, so the safety net has no net.

**Plan.**
1. `storage/checkpoints.py` — `CheckpointManager`:
   - `create(label, files: list[Path]) -> checkpoint_id` — copies the *pre-change* content of the
     files a task will touch into `<data_dir>/checkpoints/<id>/` with a manifest JSON
     (`path`, `sha256`, `existed`, `mode`).
   - `list(project_root)` → newest first.
   - `restore_file(checkpoint_id, path)` — writes the snapshot back.
   - `restore_all(checkpoint_id)` — restores every file in the manifest.
   - `diff_against(checkpoint_id, path)` → `(old, new)` for the diff viewer.
2. `AgentRuntime.run()` creates one checkpoint per task (lazily — only when the first mutating tool
   is about to execute), so read-only tasks cost nothing.
3. Restore never touches files outside the manifest → unrelated user changes survive by construction.
4. Add `.aura/` to `IGNORED_DIRS` (fixes B14).
5. UI: "Checkpoints" section in the agent panel, Restore / Diff buttons.

**Acceptance criteria.**
- After an agent writes 3 files, `restore_all` returns all 3 to their exact prior bytes.
- A file the agent never touched is byte-identical after restore.
- A file that did not exist before is **deleted** on restore.
- Creating a checkpoint for a read-only task creates no snapshot directory.
- Checkpoint operations work with `git` absent from PATH.

**Verification.** Unit tests using `tmp_path` with byte comparison; explicitly test the
"file did not exist before" case; run with a stripped `PATH` to prove no git dependency.

---

## P0-4 · Secure credential storage

**Impact 9 · Status: MISSING · Dependencies: `keyring` (verified working)**

**Plan.**
1. `core/secrets.py` — `SecretStore`:
   - `set(provider, key)` / `get(provider)` / `delete(provider)` backed by `keyring`
     (service `aura-ide`, username `provider:<name>`).
   - Fallback when no backend: write to a `0600` file and set `is_secure = False` so the UI can warn.
2. `AISettings.api_key` becomes non-persisted (`Field(exclude=True)`); a migration reads any existing
   plaintext key, moves it to the keyring, and rewrites `config.json` without it.
3. `ModelManager` resolves the key from `SecretStore` at request time.
4. Redaction helper reused from P0-2 applied to logs and transcripts.

**Acceptance criteria.**
- `config.json` contains no key material after migration.
- `SecretStore.get()` returns the same key that was set.
- With keyring unavailable, the app still works and surfaces a visible "keys stored unencrypted"
  warning.
- Migration is idempotent.

**Verification.** Test migration with a fixture config containing a key; assert the file no longer
contains it; assert round-trip via the store; assert idempotency by migrating twice.

---

## P0-5 · Wire settings that currently do nothing

**Impact 5 · Status: PARTIAL · Dependencies: P0-1 (for `context_length`)**

**Plan.** `stream` → pass through to `ModelManager.chat(stream=...)`. `context_length` → used by the
context budgeter (P1-4). `show_minimap` → removed from the model and dialog (no minimap exists;
keeping it is a lie).

**Acceptance criteria.** Each remaining setting provably changes runtime behaviour or is gone.

---

# P1 — IDE and multi-project

## P1-1 · Multi-project registry

**Impact 8 · Status: MISSING · Dependencies: P0-1**

**Plan.**
1. `core/projects.py` — `Project` (`id`, `name`, `root`, `is_git`, `languages`, `last_opened`,
   `is_trusted`, `instructions`, `exclusions`) and `ProjectRegistry` persisted in SQLite
   (`projects` table).
2. No hardcoded limit. Guard by memory instead: cap *concurrently indexed* projects based on
   available RAM and a per-project size estimate, with a configurable ceiling.
3. `WorkspaceManager` gains `set_active(project_id)` while keeping its single-root sandbox semantics
   for the *active* project — path safety must not weaken.
4. Multi-select for an agent task: `AgentRuntime` receives a list of project roots; read tools may
   cross them, write tools are restricted to the active project unless explicitly allowed.
5. UI: project switcher in the activity bar, "Add Project", per-project context menu.

**Acceptance criteria.**
- Register 3 projects, switch between them, confirm the explorer and terminal follow.
- A cross-project `search_code` returns hits from ≥2 projects with correct paths.
- A write targeting a non-active project is refused unless the task was scoped to it.
- Path traversal outside **every** registered root still raises `PermissionError`.

**Verification.** Registry CRUD tests; a 3-project fixture asserting cross-project search; a
traversal test against each root.

---

## P1-2 · Incremental project index

**Impact 7 · Status: MISSING · Dependencies: P1-1**

**Plan.** SQLite FTS5 (verified available) for text; a `symbols` table for definitions extracted by
regex per language (Python `def`/`class`, JS/TS `function`/`const`/`class`, etc.). Index only changed
files (mtime + size), respect exclusions, and never index files >1 MB or binary files.

**Acceptance criteria.**
- Indexing a 1k-file project completes and `search` returns ranked results.
- Re-index after touching 1 file processes exactly 1 file.
- `node_modules`, `.venv`, `dist`, `.git` are excluded.
- Symbol lookup finds a `def foo` in Python and a `function foo` in JS.

**Verification.** Build a synthetic 200-file tree, assert index counts, assert incremental
behaviour by counting processed files.

---

## P1-3 · Professional diff viewer

**Impact 7 · Status: PARTIAL · Dependencies: P0-3**

**Plan.** Replace the modal-only unified diff with a `DiffView` widget supporting unified and
side-by-side, per-file and per-hunk accept/reject, and sources: working tree vs git HEAD, vs
checkpoint, vs agent proposal. Hunks applied by exact-range replacement with a post-apply
verification read.

**Acceptance criteria.**
- Multi-file change shows a file list with per-file +N/−M counts.
- Accepting one hunk leaves other hunks unapplied on disk.
- Rejecting leaves the file byte-identical.
- Side-by-side and unified render the same hunks.

**Verification.** Unit tests on the hunk-application engine against `tmp_path`; UI smoke test for
rendering both modes.

---

## P1-4 · Context budgeting

**Impact 7 · Status: MISSING · Dependencies: P0-1**

**Plan.** Token estimator (chars/4 heuristic, labelled as an estimate), history trimming that keeps
the system prompt + most recent turns + tool results that are still referenced, and a hard budget
from `AISettings.context_length`. Emit a status when trimming occurs so it is never silent.

**Acceptance criteria.** A synthetic 200-turn conversation never exceeds the configured budget; the
system prompt always survives; trimming is reported in the transcript.

---

# P2 — AI capability

## P2-1 · Provider presets: Ollama Cloud, Gemini, Groq, OpenRouter

**Impact 5 · Status: PARTIAL · Dependencies: P0-4**

**Plan.** Add presets to `model_registry.py` using the verified endpoints:
- Ollama Cloud — `https://ollama.com/v1` (OpenAI-compatible), `Authorization: Bearer $OLLAMA_API_KEY`
- Google Gemini — `https://generativelanguage.googleapis.com/v1beta/openai/`
- Groq, OpenRouter — OpenAI-compatible
Plus a fallback chain (primary → fallback on transport error) and per-provider timeout.

**Acceptance criteria.** Selecting a preset fills base URL + model list; "Test Connection" reports
success/failure honestly; fallback triggers only on transport/5xx, never on a 4xx auth error.

## P2-2 · Code intelligence (Blackbox-style)

**Impact 6 · Status: MISSING · Dependencies: P1-2**

**Plan.** Go-to-definition and find-references over the symbol index; an "Explain selection" /
"Generate tests" action that seeds the agent with the selection as context; inline completion
deferred behind a feature flag (latency risk).

**Acceptance criteria.** Ctrl-click on a symbol jumps to its definition; references list is correct
for a fixture project; Explain produces a request containing the selected text.

---

# P3 / P4 — Production

| ID | Item | Impact |
|---|---|---:|
| P3-1 | Crash handler + rotating log file | 4 |
| P3-2 | Async command support (make `stop_command` real, or delete it) | 3 |
| P3-3 | Migration runner (`PRAGMA user_version` stepping) | 4 |
| P4-1 | PyInstaller spec / installer | 5 |
| P4-2 | Lockfile + pinned upper bounds | 4 |
| P4-3 | Remove `nul`, `.aura` from explorer, dead settings | 2 |
| P4-4 | `loop.call_soon_threadsafe` for approval futures | 2 |
| P4-5 | Product rename decision (AURA → WorkBuddy) | 2 |
| P4-6 | LSP client (largest remaining editor gap) | 6 |

---

## Sequencing

```
P0-1 usage ──┬─► P0-5 settings
             └─► P1-1 projects ──► P1-2 index ──► P2-2 code intel
P0-2 policy (independent)
P0-3 checkpoints ──► P1-3 diff viewer
P0-4 secrets ──► P2-1 provider presets
P1-4 context budget (needs P0-1)
```

**Every step must leave `pytest` green and the app launchable.** No item is allowed to land with
failing tests.

## Deviation from the brief's literal order

The brief lists diff viewing before token management. This backlog puts token tracking (P0-1) first
because it has no dependencies, is small, and unblocks per-project attribution and context budgeting;
the diff viewer needs checkpoints first, so it cannot be earlier than P0-3. This is the only
substantive reordering and the rationale is stated in `WORKBUDDY_FUNCTIONAL_GAP_ANALYSIS.md §3`.
