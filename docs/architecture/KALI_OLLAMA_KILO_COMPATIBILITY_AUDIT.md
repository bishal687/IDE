# KALI / Ollama / Kilo Compatibility Audit (Phase 0)

Date: 2026-12-10 (local)
Scope: Investigation only. No implementation changes made.

## 1. Repositories and versions inspected

| Component | Local evidence | Version / state | Notes |
|---|---|---|---|
| Kali IDE (this repo) | `C:\Users\Bishal\OneDrive\Desktop\Projects\IDE` git repo; `pyproject.toml` | `kali-ide` 0.2.0, Python `>=3.11`; commits `d22f455`, `702fab6` | PySide6 desktop app. Existing AI: Ollama/OpenAI-compatible/Anthropic providers, local agent runtime, Kilo CLI ACP integration. |
| Ollama (installed locally) | `ollama.exe` on PATH; `ollama --version`; `GET /api/version` | 0.40.21; API reachable at `http://127.0.0.1:11434` | `GET /api/tags` returned `{"models":[]}` (no local models installed). |
| Kilo CLI (installed locally) | `kilo` on PATH; `kilo --version`; `kilo acp --help` | 7.8.12 | ACP supported (`kilo acp` exposes Agent Client Protocol server). Kilo config commands present (`kilo config`, `kilo auth`, `kilo models`). |
| Kilo source (official, inspected via docs/GitHub) | `Kilo-Org/kilocode` docs/architecture pages | Current docs inspected 2026-12-10 (web) | Kilo CLI runtime lives in `packages/opencode/`; VS Code/JetBrains/Desktop clients talk to local `kilo serve`/ACP boundaries. "Kilo Runtime" is not a separate product name in these docs; the runtime is the Kilo CLI agent engine. |
| Ollama docs (official) | `https://kilo.ai/docs/ai-providers/ollama`, `https://ollama.com/` refs | Docs inspected 2026-12-10 | Local Ollama provider uses `http://localhost:11434/v1` (OpenAI-compatible) and model IDs like `ollama/<model_name>`. Local provider is distinct from Ollama Cloud. |

## 2. What Kali already has (relevant)

- **Local model/provider layer:** `src/aura/ai/providers/ollama.py` uses Ollama native `/api/chat` + `/api/tags`; `model_manager.py` supports `ollama`, `ollama_cloud`, `llamacpp`, OpenAI-compatible providers, Anthropic. No Ollama install/service/model-pull management.
- **Agent runtime:** `src/aura/agent/runtime.py` runs KALI's own tool loop (`AgentTools`) with permission gating (`core/permissions.py`), session persistence, checkpoints, change tracking, usage tracking. This is KALI's runtime, not Kilo's.
- **Kilo integration:** `src/aura/integrations/kilo_cli.py` + `kilo_acp.py` + `acp_transport.py` + `kilo_process.py`. ACP v1 client can initialize, session new/load/list/close/fork/set mode/model (capability-gated), stream structured events, handle permission requests, cancel prompts. Chat panel can run Kilo ACP or legacy `kilo run` fallback.
- **Managed local execution:** `core/process_supervisor.py` supervises local commands with timeout/cancel/output capture; agent tools use workspace-scoped file ops and permission decisions. Kilo ACP permission requests are surfaced in UI and audited.
- **UI:** Model dialog configures provider/base URL/model/API key and tests connection by listing models. Chat panel has agent selector (KALI/Kilo), Kilo model selector, Kilo session selector, auto-approve toggle. No Ollama service/install/model-download/hardware UI.
- **Storage/config:** SQLite schema v6 includes sessions, audit, usage, projects, checkpoints, project memory, kilo sessions, tasks, agent changes. Config stores AI provider/model/base URL; API key intended for keyring.

## 3. Kilo CLI / Kilo Runtime responsibility split (verified)

| Piece | Responsibility | Evidence |
|---|---|---|
| Kilo CLI (`kilo`) | User-facing CLI/TUI/server entrypoint; also exposes `acp`, `serve`, `models`, `config`, `auth`, `run`, etc. | Local `kilo --help` / `kilo acp --help`; Kilo docs. |
| Kilo CLI runtime / agent engine | Orchestrates sessions, model calls, tools, permissions, MCP/LSP/config/persistence; local server mode (`kilo serve`) and ACP server (`kilo acp`). | `Kilo-Org/kilocode` architecture docs: "Kilo CLI runtime = Local agent engine in `packages/opencode/`"; "Kilo ACP server starts local Kilo CLI runtime". |
| Kilo clients (VS Code/JetBrains/Desktop/Console) | Drive local runtime over HTTP/SSE/ACP/SDK; own UI and client-specific integration. | Kilo architecture docs for VS Code/JetBrains/Desktop. |
| Kilo Runtime (as requested term) | No separate official product named "Kilo Runtime" found in inspected docs. The actionable runtime boundary is the Kilo CLI agent engine (`kilo acp` / `kilo serve`) and its provider/tool system. | Docs consistently say "Kilo CLI runtime"; no separate "Kilo Runtime" repo/package identified. |

**Implication for Kali:** integrate with the *actual* Kilo CLI/ACP/runtime contracts. Do not invent a separate Kilo Runtime SDK unless a concrete package/repo is identified during implementation. Kali should own UI, local Ollama lifecycle, hardware checks, model-role selection, and permission-gated managed execution; Kilo should own Kilo-agent task execution when the user selects Kilo.

## 4. Ollama + Kilo provider contract (verified from docs)

- Local Ollama daemon: `ollama serve`, default API `http://127.0.0.1:11434`.
- Kilo local provider config (CLI config): `provider.ollama.baseURL` (OpenAI-compatible endpoint) and `model: "ollama/<model_name>"`.
  - Example: `{"provider":{"ollama":{"baseURL":"http://localhost:11434/v1"}},"model":"ollama/qwen3-coder:30b"}`.
- Custom/unlisted local models can be registered under `provider.ollama.models.<name>` with `name`, `tool_call`, `limit.context`, `limit.output`.
- Local Ollama provider is distinct from Ollama Cloud (`ollama-cloud/...` / hosted gateway path). No API key required for local Ollama.
- Kilo docs recommend `qwen3-coder:30b` for local coding; alternative `devstral:24b`. Docs note 30B can fail tool calls more than 480B; smaller models may have unreliable tool use.
- Kilo docs mention ~24GB+ GPU VRAM or 32GB+ unified memory for recommended larger local models (hardware guidance; real suitability depends on quantization/runtime/context).
- Kilo CLI config can also be edited via `kilo config` / JSON config (`~/.config/kilo/kilo.json` or project `kilo.json`/`kilo.jsonc` per docs).

## 5. Local machine snapshot (observed)

| Item | Value | Confidence |
|---|---:|---|
| OS | Windows (win32), PowerShell shell | High |
| CPU | Snapdragon(R) X X126100 Qualcomm Oryon, 8 cores / 8 logical | High |
| RAM | 16,759,111,680 bytes (~15.61 GiB) | High |
| GPU | Qualcomm Adreno X1-45, AdapterRAM reported 0, driver 31.0.152.0 | Medium (Windows GPU memory reporting often unreliable for integrated GPU) |
| Node.js | v24.14.0 | High |
| Python | 3.13.4 | High |
| Ollama | 0.40.21 installed, API reachable, no models installed | High |
| Kilo CLI | 7.8.12 installed, ACP available | High |

**Hardware implication:** this machine is not a safe default target for automatic 24B/30B coding-model downloads. It may run smaller quantized models; 30B/24B should be warned/blocked behind explicit confirmation and compatibility checks.

## 6. Compatibility matrix (proposed / verified)

| Area | Verified now | Compatible target for implementation | Risk / note |
|---|---|---|---|
| Kali Python runtime | Python 3.13.4 present; project requires >=3.11 | Keep Python >=3.11,<3.14 support as currently declared | No Python upgrade required. |
| Kilo CLI | Local 7.8.12, ACP works | Pin support floor to tested Kilo 7.8.x; prefer latest 7.8.x only after ACP/provider smoke tests | Do not auto-upgrade. Kilo moves fast; config schema/auth behavior may change. |
| Kilo CLI runtime | ACP v1 used by Kali | Continue ACP v1 JSON-RPC client | Kali already has ACP transport/client; extend, don't replace. |
| Kilo provider config for Ollama | Docs show `provider.ollama.baseURL=http://localhost:11434/v1`, `model=ollama/<name>` | Generate/validate this schema; support project/global config locations Kilo actually reads | Verify exact config precedence on Windows (`%USERPROFILE%\.config\kilo\kilo.json`, project `kilo.json`/`.opencode` legacy paths) before writing. |
| Ollama runtime | 0.40.21 local, API reachable | Support Ollama >=0.3 API shape already used (`/api/tags`, `/api/chat`), prefer tested 0.40.x+ | Use official API endpoints; do not assume GPU fields present. |
| Ollama local API | `127.0.0.1:11434` default | Keep local-only default; expose base URL only as advanced setting | Never default to remote/cloud endpoint. |
| Model: qwen3-coder:30b | Kilo-recommended primary candidate | Offer only when hardware check passes (high RAM/VRAM/unified memory) and user confirms | Not suitable as default on this 16GB ARM laptop. Tool-calling reliability still model-dependent. |
| Model: devstral:24b | Kilo alternative candidate | Same gating as 30B; evaluate actual Ollama tag/availability | Also likely too heavy for this machine. |
| Smaller fallback models | Not selected yet | Detect installed/available small coding models; recommend based on measured RAM/VRAM/disk and tool-call smoke test | Must not claim coding-agent parity with 30B models. |
| Kali agent tool calling | KALI runtime supports tool loop | Keep KALI runtime tool schema for KALI agent; for Kilo agent rely on Kilo ACP tools/permissions | Do not mark "agent-compatible" from chat-only success. |

## 7. Gaps against the requested end state

1. **Ollama lifecycle/service management missing:** no install/start/stop/restart/health/crash recovery/adoption state.
2. **Model management missing:** no pull/progress/cancel/delete/loaded-state/ps/show/details in UI; current Ollama provider only lists tags and chats.
3. **Hardware-aware selection missing:** no RAM/VRAM/GPU/disk probe, no model fit scoring, no large-model confirmation gate.
4. **Kilo config integration incomplete:** Kali can run Kilo ACP but does not read/write/validate Kilo provider config (`provider.ollama.baseURL`, `ollama/<model>`), does not sync installed Ollama models into Kilo config.
5. **Kilo runtime/provider boundary needs explicit design:** current code mixes "KALI agent runtime" and "Kilo CLI ACP" concepts; docs/UI must separate them.
6. **Tool-calling validation missing:** no automated matrix proving model can emit valid tool calls, multi-step tool use, recovery, cancellation, permission denial.
7. **Model roles missing:** one active model setting; no coding/fast/review/prompt/autocomplete role mapping.
8. **Runtime activity UI missing:** no Ollama process/model load/active inference/resource view.
9. **Offline/privacy controls incomplete:** local default exists, but no explicit "local-only mode" switch/network dependency indicators/telemetry controls.
10. **Version/compatibility manager missing:** no supported-version matrix, safe update/rollback, or config-preserving upgrade flow.

## 8. Proposed implementation plan (after approval)

### Phase 1 - Ollama managed runtime (Kali-owned)
- Add `src/aura/integrations/ollama_runtime.py` (or `services/ollama/`) for detection, version, API health, service start/stop/restart, process ownership metadata, log tail, and safe command execution via `ProcessSupervisor`.
- Persist managed-process metadata in SQLite/config (pid, start mode, owned-by-kali, endpoint). Never kill non-owned processes without confirmation.
- Add settings/UI status card: installed, version, endpoint, running, health, last error.

### Phase 2 - Hardware/model fit engine
- Add `src/aura/core/hardware.py` for RAM/storage/CPU/GPU detection with Windows-safe probes and explicit "unknown" states.
- Add `src/aura/ai/model_catalog.py` + `model_fit.py` with curated profiles (lightweight/balanced/advanced/custom), required-memory heuristics, context defaults, tool-call capability flags, and source metadata.
- Block/warn before large pulls; require confirmation for >=24B models or when fit is unknown/insufficient.

### Phase 3 - Ollama model management
- Extend Ollama provider/integration for `/api/tags`, `/api/ps`, `/api/show`, `/api/pull` (streaming progress), `/api/delete`, load/unload where supported.
- Add model-center UI: installed/available/recommended/running, size, quantization (only when reported), compatibility, download/cancel/delete/test.
- Route all commands through managed runtime; no terminal instructions required.

### Phase 4 - Kilo CLI provider integration
- Add `src/aura/integrations/kilo_config.py` to read/validate/write Kilo config safely (backup, atomic write, schema-aware merge).
- Auto-detect local Ollama and available models; generate `provider.ollama.baseURL=http://127.0.0.1:11434/v1` and selected `model=ollama/<name>`.
- Add custom-model registration for missing models (`tool_call`, context/output limits) with user-visible defaults and validation.
- Keep Kilo Cloud/BYOK paths untouched; never emit `ollama-cloud/...` for local mode.

### Phase 5 - Kilo runtime integration (real boundary)
- Keep Kilo agent execution on Kilo ACP (`kilo acp`) as the runtime boundary.
- Extend ACP client for model/provider-aware session setup where supported (`session/set_config_option`, config options, model selectors) and surface unsupported capabilities clearly.
- For KALI's native agent, keep existing Python runtime but add Ollama OpenAI-compatible endpoint option (`/v1`) when tool-calling behavior is better than native `/api/chat`; make it configurable and tested.
- No duplicated provider stack inside Kali beyond adapter glue.

### Phase 6 - Tool-calling/agent validation
- Add a model-capability test harness (mock + opt-in real Ollama) for tool-call emission, argument validity, multi-tool sequences, tool-result continuation, cancellation, permission deny, and stop conditions.
- Mark models as `chat`, `tool-capable-candidate`, or `agent-validated` based on actual test runs; never infer from name alone.

### Phase 7 - Agent Chat integration
- Surface provider/model/role, Kilo runtime status, tool activity, approvals, task history, cancel/retry, and model switching in chat.
- Keep chain-of-thought hidden; show tool events and status only.
- Preserve unrelated task history on model switch.

### Phase 8 - Model roles
- Add role config (`coding_agent`, `fast_assistant`, `code_review`, `prompt_enhancement`, `documentation`, `autocomplete`) mapped to installed models/providers.
- Validate role assignment against capability flags; provide fallback suggestions.

### Phase 9 - Performance/resource management
- Track loaded models (`/api/ps`), memory pressure, active requests, timeouts, cancellation.
- Prevent concurrent large pulls/inference overload; unload/switch with warnings.
- Expose context-window/output settings; show compaction/truncation events.

### Phase 10 - Offline/privacy mode
- Add explicit local-only mode toggle; block non-local model endpoints when enabled.
- Add telemetry/network indicators and clear "requires internet" labels for model downloads/updates/cloud providers.

### Phase 11 - Frontend
- Add Model Center / Provider Settings / Runtime Activity panels by extending existing settings/chat/sidebar patterns (no duplicate dashboards).
- Reuse existing KALI design tokens/widgets.

### Phase 12-14 - Tests/docs/versioning
- Unit tests for config parsing, hardware fit, model catalog, Kilo config merge, Ollama API adapters.
- Integration tests (mock Ollama/Kilo) for lifecycle and UI state.
- Opt-in real local tests gated by environment and available model.
- Add compatibility manager and docs listed in the brief with actual results.

## 9. Acceptance criteria status (Phase 0)

Phase 0 deliverable is complete:
- Kali, Kilo CLI, local Ollama, and official Kilo/Ollama docs inspected.
- Kilo CLI vs runtime boundary identified.
- Compatibility matrix drafted.
- Implementation plan drafted.
- No code/dependency/model-download changes performed.

**Blocked on approval before Phase 1 implementation.**
