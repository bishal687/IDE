# AURA IDE — Technical Decisions

## 1. Decision Summary

This document records initial technical decisions for AURA IDE. Decisions are optimized for Windows 11 ARM64, 16 GB shared RAM, local-first AI, and safe autonomous coding.

Status legend: **Accepted** = approved for initial implementation; **Proposed** = default direction, validate during implementation; **Deferred** = decide after evidence.

## 2. Core Platform Decisions

### TD-001 — Python 3.11 + PySide6 Desktop App
- **Status**: Accepted
- **Decision**: Use Python 3.11 and PySide6 for the desktop IDE.
- **Rationale**: Matches required stack; Qt provides mature dock widgets, editor hosting, process integration, and native desktop UX.
- **Tradeoff**: Python UI/apps have higher baseline memory than native C++; mitigated by modular loading and strict memory budgeting.
- **Validation**: Confirm PySide6 Windows ARM64 wheels and runtime stability in Phase 0.

### TD-002 — `src/` Package Layout
- **Status**: Accepted
- **Decision**: Use `src/aura` package with explicit subpackages for UI, core, AI, agent, tools, index, integrations, storage.
- **Rationale**: Prevents import shadowing, clarifies boundaries, simplifies packaging/testing.
- **Tradeoff**: Slightly more boilerplate than flat layout.

### TD-003 — Qt Signal/Event-Driven UI
- **Status**: Accepted
- **Decision**: Use Qt signals/slots for UI updates; background work runs in worker threads/processes, never blocking UI thread.
- **Rationale**: Required for streaming AI output, terminal output, and responsive editor.
- **Tradeoff**: Threading discipline required; all UI mutations must occur on main thread.

## 3. Editor and IDE Decisions

### TD-004 — QScintilla as Primary Editor Component
- **Status**: Proposed
- **Decision**: Use QScintilla for code editing, syntax highlighting, markers, and basic autocomplete.
- **Rationale**: Mature Scintilla-based editing component with Python/Qt integration.
- **Tradeoff**: ARM64 wheel availability and feature parity with modern LSP editors may be limited.
- **Fallback**: If QScintilla ARM64 packaging is problematic, use `QPlainTextEdit` + Pygments/Tree-sitter highlighting MVP, then revisit editor component.
- **Validation**: Phase 0 wheel/install test on Windows ARM64.

### TD-005 — Tree-sitter for Structural Code Awareness
- **Status**: Proposed
- **Decision**: Use Tree-sitter for incremental parsing, symbol extraction, and context selection.
- **Rationale**: Better structural understanding than regex-only parsing; useful for agent context.
- **Tradeoff**: Grammar packages and binary compatibility on ARM64 must be verified.
- **Fallback**: Regex/ctags-like symbol extraction for MVP; Tree-sitter optional enhancement.

### TD-006 — Search Strategy
- **Status**: Accepted
- **Decision**: Implement `search_code` with pluggable backend: ripgrep subprocess when available, Python indexed fallback otherwise.
- **Rationale**: Ripgrep is fast and reliable; fallback keeps feature working in minimal environments.
- **Tradeoff**: External binary dependency for best performance.

## 4. AI Runtime Decisions

### TD-007 — Local Provider Abstraction
- **Status**: Accepted
- **Decision**: Define a provider adapter interface; implement llama.cpp and Ollama adapters.
- **Rationale**: Avoids vendor/runtime lock-in; supports optional Ollama while keeping llama.cpp path.
- **Contract**:
  - `list_models()`
  - `load_model()` / `unload_model()` where applicable
  - `generate()`
  - `stream_generate()`
  - `health()`

### TD-008 — llama.cpp as Primary Runtime
- **Status**: Proposed
- **Decision**: Prefer llama.cpp server for primary local GGUF inference.
- **Rationale**: Strong GGUF ecosystem, quantization support, CPU-first viability on ARM64; can run as managed local process.
- **Tradeoff**: GPU acceleration on Qualcomm Adreno/Windows ARM64 may be limited or immature; expect CPU-heavy operation initially.
- **Mitigation**: Default to small quantized models, conservative context, streaming, and clear performance expectations.

### TD-009 — Ollama as Optional Provider
- **Status**: Accepted
- **Decision**: Support Ollama through local HTTP API when installed and user-enabled.
- **Rationale**: Improves usability for users already managing models with Ollama.
- **Tradeoff**: Another runtime to test; behavior/model naming differs from llama.cpp.
- **Rule**: Ollama is optional; no core feature depends exclusively on it.

### TD-010 — Single Active Large Model
- **Status**: Accepted
- **Decision**: Only one large chat/code model loaded at a time.
- **Rationale**: 16 GB shared RAM cannot safely support multiple large concurrent models.
- **Tradeoff**: Role switches are logical, not model-specialized.
- **Mitigation**: Role profiles and context selection provide specialization without extra model residency.

### TD-011 — GGUF Quantized Model Preference
- **Status**: Accepted
- **Decision**: Prefer GGUF quantized models; recommend 3B-8B class models depending on quantization and context.
- **Rationale**: Quantization reduces RAM footprint and improves feasibility on target hardware.
- **Initial guidance**:
  - Comfortable: 3B-4B Q4/Q5, 4K-8K context.
  - Possible with care: 7B-8B Q4, short context, minimal background load.
  - Avoid by default: multiple models, large context windows, unquantized/FP16 local models.

## 5. Agent Decisions

### TD-012 — State-Machine Agent Loop
- **Status**: Accepted
- **Decision**: Implement agent as explicit state machine with persisted transitions.
- **Rationale**: Improves reliability, debuggability, cancellation, and resume behavior.
- **Tradeoff**: More upfront design than simple prompt-response loop.

### TD-013 — Structured Tool Calling with Validation
- **Status**: Accepted
- **Decision**: Use Pydantic schemas for tool arguments/results. Prefer structured JSON tool calls; repair/validate before execution.
- **Rationale**: Prevents malformed/destructive tool execution and creates auditable records.
- **Tradeoff**: Some local models are weaker at strict JSON; adapter must include retry/repair strategy.

### TD-014 — Sequential Role Profiles
- **Status**: Accepted
- **Decision**: Specialized agents are role profiles executed sequentially over the same model/runtime.
- **Rationale**: Meets requirement for specialized roles while conserving memory.
- **Tradeoff**: Less parallelism than multi-model multi-agent systems.
- **Mitigation**: Clear handoff artifacts: plan, patch, test report, review findings.

### TD-015 — Context Budgeting and Summarization
- **Status**: Accepted
- **Decision**: ContextManager selects minimal relevant context using file references, recent errors, git diff, and symbol hits; old turns summarized.
- **Rationale**: Context length and RAM are constrained; irrelevant context degrades local model quality.
- **Tradeoff**: Summarization can lose detail; full logs remain in SQLite.

## 6. Tooling and Security Decisions

### TD-016 — Workspace Sandbox Enforcement
- **Status**: Accepted
- **Decision**: Every file tool resolves real paths and denies access outside selected workspace unless explicitly approved by future extension policy.
- **Rationale**: Prevents agent from reading/writing arbitrary system files.
- **Checks**: absolute path normalization, symlink/junction resolution, prefix boundary check.

### TD-017 — Approval-Gated Dangerous Actions
- **Status**: Accepted
- **Decision**: Require approval for shell commands, package installs, file deletes, and bulk/destructive edits by default.
- **Rationale**: Autonomous coding requires user control and safety.
- **Tradeoff**: More prompts; mitigated by configurable allowlists for safe read-only commands.

### TD-018 — Diff-First Patch Application
- **Status**: Accepted
- **Decision**: Existing file edits go through patch/diff workflow; writes are atomic; optional Git checkpoint before apply.
- **Rationale**: Reduces accidental file corruption and supports rollback.
- **Tradeoff**: Patch generation is harder for weaker models; fallback to targeted write with explicit diff preview.

### TD-019 — Subprocess Command Runner
- **Status**: Accepted
- **Decision**: Use `QProcess`/subprocess abstraction with cwd bound to workspace, timeout, output cap, and cancellation.
- **Rationale**: Needed for terminal, tests, Git, and runtime management.
- **Security**: No shell=True by default; pass argument vectors where possible; log and approve commands.

## 7. Storage and Persistence Decisions

### TD-020 — SQLite for Local Persistence
- **Status**: Accepted
- **Decision**: Use SQLite with WAL mode for sessions, tasks, messages, tool calls, audit logs, and settings metadata.
- **Rationale**: Lightweight, local, transactional, easy to package.
- **Tradeoff**: Single-writer constraints; acceptable for single-user desktop app.

### TD-021 — Pydantic for Contracts and Config
- **Status**: Accepted
- **Decision**: Use Pydantic models for config, tool schemas, API payloads, and persisted record validation.
- **Rationale**: Strong validation and clear contracts across module boundaries.
- **Tradeoff**: Minor runtime overhead; negligible compared to model inference.

## 8. Testing Decisions

### TD-022 — Layered Test Strategy
- **Status**: Accepted
- **Decision**: Use pytest for unit/integration, pytest-qt for UI smoke, mock LLM adapters for deterministic agent tests.
- **Rationale**: Local AI is nondeterministic and heavy; most tests must be deterministic and fast.
- **Test layers**:
  - Unit: pure logic, schemas, sandbox, patching, budgeting.
  - Integration: SQLite, Git temp repos, tool dispatcher, mock provider HTTP.
  - UI: startup, open/edit/save, chat, approval flow.
  - E2E smoke: fixture workspace with tiny/local mock model.

### TD-023 — Quality Gates
- **Status**: Accepted
- **Decision**: Each major module requires tests and lint/type checks before moving on.
- **Baseline commands**:
  - `pytest`
  - `ruff check .`
  - `mypy src` (when typing coverage is sufficient)
- **Tradeoff**: Slower early velocity; prevents compounding defects.

## 9. Packaging and Distribution Decisions

### TD-024 — No Packaging Pipeline (local-only app)
- **Status**: Accepted (replaces earlier PyInstaller/Nuitka proposal)
- **Decision**: Do not build an installer or release pipeline. Run from the checkout with
  `python -m aura` or `python scripts/dev.py`.
- **Rationale**: The app is for personal local development. Deployment, hosting and CI add
  maintenance cost with no benefit.
- **Consequences**: No cross-machine distribution guarantee; a fresh machine needs Python 3.11+
  and `python -m pip install -e .[dev]`.

### TD-025 — No Bundled Large Models
- **Status**: Accepted
- **Decision**: Do not vendor GGUF models. Users point the app at a local model server
  (Ollama or llama.cpp) or configure a remote provider.
- **Rationale**: Model files are large and user-specific.
- **Tradeoff**: First-run setup needs one model to be pulled.

## 10. MCP Integration Decision

### TD-026 — MCP as Permissioned Optional Integration
- **Status**: Proposed
- **Decision**: Implement MCP client after core IDE/agent is stable; MCP tools are namespaced and permission-gated.
- **Rationale**: MCP extends capability but increases attack surface and complexity.
- **Rule**: MCP servers are disabled by default; enabling a server requires explicit user configuration and tool approval policy.

## 11. Key Risks and Mitigations

| Risk | Impact | Likelihood | Mitigation |
|------|--------|------------|------------|
| PySide6/QScintilla ARM64 wheel gaps | Blocks IDE/editor foundation | Medium | Phase 0 validation; fallback editor plan |
| Local inference too slow on CPU | Poor agent UX | High | Small quantized models, short context, streaming, task chunking |
| Model outputs invalid tool JSON | Tool execution failures | High | Strict schema validation, repair retries, constrained prompts |
| Agent makes unsafe file/command actions | Data loss/security issue | Medium | Sandbox, approvals, audit log, checkpoints, no shell=True default |
| Memory pressure causes instability | Crashes/sluggish UI | Medium | Single-model policy, telemetry, cache limits, conservative defaults |
| Tree-sitter grammar packaging issues | Reduced code intelligence | Medium | Optional feature flag; regex fallback |

## 12. Decision Review Process

- Major architecture changes require an ADR in `docs/architecture/adr/`.
- ADR template: Context, Decision, Alternatives, Consequences, Validation.
- Revisit Proposed decisions at the end of the phase where they are first implemented.