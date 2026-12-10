# WORKBUDDY / AURA — Functional Gap Analysis

**What separates the audited codebase from the brief's Definition of Done.**
Source: `WORKBUDDY_COMPLETE_PROJECT_AUDIT.md`, `WORKBUDDY_FEATURE_INVENTORY.md`,
`WORKBUDDY_DEPENDENCY_AUDIT.md`. Prioritised plan: `WORKBUDDY_PRIORITIZED_IMPLEMENTATION_BACKLOG.md`.

---

## 0. The gap in one paragraph

AURA already does the hard part: it runs, it edits real files, it has a real multi-step agent loop
with a real approval gate, and it has 50 passing tests. What it lacks is everything that turns a
working agent into a **safe, accountable, multi-project product**: it cannot tell you what it spent,
it cannot roll back what it changed, it cannot distinguish `git status` from `rm -rf /`, it cannot
hold more than one project, and it stores your API key in a text file. Those five gaps are not
polish — they are the difference between "demo" and "something you leave running on a client's repo".

---

## 1. Gap register

Each gap: **ID, impact (1–10), status, why it matters, why it exists, dependencies.**

### P0 — Blockers

#### G1 — No token usage or cost accounting — impact **10** — MISSING

- **Why it matters:** The brief makes token tracking a hard deliverable and a real-world necessity.
  Without it a user cannot budget, cannot detect a runaway agent loop, and cannot attribute spend to
  a project or task. Kilo Code and every commercial AI IDE expose this; its absence is the single
  most obvious "not a real product" signal.
- **Why it exists:** `StreamChunk.raw` (`ai/base.py:32`) carries the provider payload — which
  contains `usage` for OpenAI, `prompt_eval_count`/`eval_count` for Ollama, and `usage` for
  Anthropic — but no code ever reads it. The data is *received and thrown away*.
- **Dependencies:** none. Can be built immediately against the existing adapter protocol.

#### G2 — No command approval policy — impact **10** — MISSING

- **Why it matters:** The brief requires "fully automated functionality" with auto-approval, plus
  hard blocking of destructive commands. Today `run_command` is `shell=True` with a single binary
  modal: `git status` and `rm -rf /` get the same dialog. A user cannot say "auto-approve read-only
  git commands" or "never run `curl | sh`". This makes autonomous operation impossible to offer
  safely, which blocks the brief's central promise.
- **Why it exists:** `RISKY_TOOLS` (`agent_tools.py:264`) is a flat set of names. There is no
  command string analysis, no allowlist, no workspace trust, no denylist.
- **Dependencies:** needs `audit_log` writes (table exists, D4 — nothing calls it).

#### G3 — No checkpoints / rollback — impact **9** — MISSING

- **Why it matters:** An agent that edits files with no undo is not shippable. `_backup()` writes
  `.bak` files but **nothing reads them**, so there is no restore path at all. The brief requires
  checkpoints, rollback, and file-level restoration.
- **Why it exists:** The backup mechanism was written as a safety net but never wired to a restore
  API or UI.
- **Dependencies:** none. Independent of git (must be, because of F3).

#### G4 — Plaintext API keys — impact **9** — MISSING

- **Why it matters:** The brief explicitly forbids exposing keys to logs, storage, or source
  control. `AISettings.api_key` is a plain `str` written to `config.json` in a user config
  directory. Any backup tool, any screen share, any `cat config.json` leaks it.
- **Why it exists:** Simplest thing that worked.
- **Dependencies:** `keyring` (installed and verified — `WinVaultKeyring`, roundtrip OK).

#### G5 — Settings that do nothing — impact **5** — PARTIAL

- **Why it matters:** The brief says "Do not create settings that only change visual controls."
  Three do exactly that: `context_length` (never read), `stream` (never read, hardcoded True),
  `show_minimap` (no minimap exists). A user who sets context length and sees no effect loses trust
  in every other setting.
- **Dependencies:** `context_length` must be wired once context budgeting (G11) exists; `stream` is
  a one-line fix; `show_minimap` should be removed.

### P1 — Required IDE capability

#### G6 — Single-project only — impact **8** — MISSING

- **Why it matters:** The brief requires "more than two projects simultaneously" (Qoder-style).
  `WorkspaceManager` holds exactly one root. There is no registry, no switching, no cross-project
  search, no per-project instructions.
- **Why it exists:** Built as a single-workspace editor from the start.
- **Dependencies:** G1 (per-project usage attribution needs a project id to attribute to).

#### G7 — No code indexing — impact **7** — MISSING

- **Why it matters:** `search_code` walks the tree and reads every file per call. On a 50k-line repo
  that is ~1s, and the agent calls it repeatedly per task. Quick-open re-walks the tree every time.
  This is a direct performance and agent-quality problem (the agent burns steps on slow searches).
- **Dependencies:** none, but pairs naturally with G6 (index per project).

#### G8 — Diff viewer is unified-only and all-or-nothing — impact **7** — PARTIAL

- **Why it matters:** The brief requires side-by-side diff, per-file and per-hunk accept/reject, and
  comparison against git HEAD and checkpoints. Today there is one unified diff inside a modal with
  three buttons.
- **Dependencies:** G3 (checkpoint comparison needs checkpoints).

#### G9 — No context budgeting — impact **7** — MISSING

- **Why it matters:** Conversation history is unbounded. A long session will exceed the model's
  context window and the provider will error mid-task. There is no truncation, summarisation, or
  retrieval-based selection.
- **Why it exists:** `AISettings.context_length` was declared but never wired into the runtime.
- **Dependencies:** G1 (need token counts to budget).

### P2 — Differentiating AI capability

#### G10 — No code intelligence — impact **6** — MISSING

- **Why it matters:** The brief requires a Blackbox-style feature set: symbol search, go-to-definition,
  find-references, inline completion, explain/generate actions. None exist. This is the most visible
  distance from Cursor/Blackbox.
- **Dependencies:** G7 (needs a symbol index).

#### G11 — Provider coverage is narrow — impact **5** — PARTIAL

- **Why it matters:** The brief asks specifically about Ollama Cloud and multiple free APIs
  (Gemini free tier, etc.). The architecture already supports them via the OpenAI-compatible
  fallthrough — but there are no presets, no fallback chain, no per-provider timeout, and the user
  must know the exact base URL and header format.
- **Dependencies:** G4 (keys must be stored securely first).

### P3 / P4 — Production readiness

| ID | Gap | Impact | Note |
|---|---|---:|---|
| G12 | No LSP (no completion/diagnostics/goto) | 6 | Largest editor gap; large effort |
| G13 | No real PTY terminal | 5 | Interactive processes impossible |
| G14 | No git write operations | 5 | Read-only git |
| G15 | No installer / no lockfile | 5 | Cannot distribute reproducibly |
| G16 | No crash handler / no log file | 4 | Support impossible |
| G17 | No MCP | 4 | Extensibility |
| G18 | No code folding / minimap | 3 | Blocked by QScintilla unavailability |
| G19 | Dead tool surface (`_commands`, `stop_command`) | 2 | Misleading API |
| G20 | `asyncio.Future.set_result` from Qt thread | 2 | Latent race |

---

## 2. Explicitly out of scope (with reasons)

| Item | Reason |
|---|---|
| Monaco editor | Requires `QWebEngineView` + JS bridge; defeats "lightweight" |
| Direct Kilo Code TS module reuse | No TS↔Python binding path; MIT allows copying but there is nothing copyable into Python |
| VS Code extension compatibility | Different extension host architecture entirely |
| Interactive debugger (DAP) | Large; no DAP client exists and no debugger in scope for this pass |
| MCP client | Deferred; P3 |
| Web project preview | Deferred; P3 |

## 3. Sequencing rationale

The order is **not** the brief's literal order. Two deviations, both justified:

1. **Token tracking (G1) moves ahead of the diff viewer.** The brief lists diff before token
   management. But G1 has zero dependencies, is ~200 lines, and everything downstream (per-project
   attribution G6, context budgeting G9) needs it. The diff viewer (G8) in turn needs checkpoints
   (G3). So the dependency-correct order is G1 → G2 → G3 → G4, then G6 → G8.
2. **Approval policy (G2) moves ahead of checkpoints (G3).** Both are P0. G2 unblocks the brief's
   "fully automated" requirement, which is a headline capability; G3 is safety. Neither can be
   skipped, but G2 delivers more of the brief's stated intent per line of code.

Everything else follows the brief: IDE foundation → agent → diff → code intelligence → production.
