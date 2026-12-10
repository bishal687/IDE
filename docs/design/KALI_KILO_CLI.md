# KALI — Kilo ACP v1 integration

KALI uses the separately installed Kilo CLI for Kilo-managed inference and
tools. It does not install another agent, require a new paid API, or replace
KALI's Python/PySide6 runtime.

## Architecture

- `integrations/kilo_process.py` discovers Kilo through `PATH`, resolves
  Windows npm shims to their Node executable and package entry point, launches
  ACP with separate stdin/stdout/stderr, and terminates the process tree.
- `integrations/acp_transport.py` implements newline-delimited JSON-RPC,
  concurrent request matching, notifications and server requests, timeouts,
  cancellation, structured errors, stderr diagnostics, and EOF handling.
- `integrations/kilo_acp.py` implements ACP v1 initialization, capability
  discovery, authentication discovery, sessions, model/mode configuration,
  typed session/tool/plan/permission events, prompt cancellation, health, and
  reconnect.
- `integrations/kilo_cli.py` is only the compatibility path for `kilo run`.
  KALI asks before using it when ACP is unavailable and identifies it as legacy
  text mode.
- The chat panel runs discovery and ACP requests outside the Qt GUI thread.
  One ACP process is reused by the panel and stopped on application shutdown.
- Project-local `.kilocode/kilo.json` config registers the installed Ollama
  model for Kilo ACP and points Kilo at Ollama's OpenAI-compatible `/v1`
  endpoint. The model picker discovers local Ollama models and uses the
  `ollama/<model>` provider ID; KALI Runtime continues to use its native Ollama
  API adapter and its own provider selection in Tools → AI Model.
- SQLite schema v4 stores project-scoped Kilo session metadata only: IDs,
  version, title, timestamps, mode/model, and status. KALI does not copy Kilo's
  conversation history into its database.

## Permissions and authentication

ACP permission requests are shown with the choices Kilo offered. The decision
is sent back through ACP and audited against the current KALI session. Audit
records include the operation and decision, not Kilo's raw tool input.
Automatic approval remains off by default and, when explicitly enabled for a
task, selects only `allow_once`.

Kilo remains responsible for its own tools. ACP is not an operating-system
sandbox; KALI does not claim that every filesystem or terminal action is
mediated or backed up. Initialization is not proof of authentication. KALI
shows `unknown` when the installed Kilo version does not expose authentication
status and directs terminal-based login through `kilo auth login` when needed.

## Verification

Mock ACP-server tests cover process discovery, framing, concurrent responses,
notifications, malformed JSON, EOF, timeouts, cancellation, capability gates,
session lifecycle, structured events, permissions, storage, and GUI-thread
responsiveness.

Actual local Kilo **7.8.12** was exercised without submitting a prompt:

- ACP initialized with protocol version 1.
- Session new, load, list, and close succeeded.
- Kilo advertised load/list/close/fork session capabilities; it did not expose
  authentication status, so the verified auth state remained unknown.
- The launcher resolved the installed npm shim to Node and Kilo's package entry
  point without a machine-specific path.
- Measured timings in the latest no-prompt run: process spawn 0.053 s;
  initialize 7.771 s; session new 0.010 s; session load 0.015 s; shutdown
  0.544 s. The child exited with code 0. These are single-run timings, not a
  benchmark.
- A two-second idle sample reported 38,109,184 bytes working set and 0.03125
  seconds CPU delta. This is a single local sample, not a benchmark.

The capability and timing sample above made no live model request, so it does
not establish first-event latency or real-model cancellation performance.
Mock tests cover prompt streaming and cancellation. Kilo session content remains
in Kilo's own storage, and KALI cannot reopen it if that underlying session is
unavailable.

The local Ollama model was subsequently selected through ACP and completed a
smoke turn (`end_turn`). The model returned unrelated task-like JSON instead of
following a trivial response instruction, so this verifies provider routing
only—not reliable tool use or coding quality.
