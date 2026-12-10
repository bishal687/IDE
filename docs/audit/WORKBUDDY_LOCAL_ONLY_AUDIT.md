# AURA IDE — Local-Only Audit

Date: 2026-12-10. Scope: the repository at `IDE/` (package `aura-ide`, app name AURA IDE).

## 1. Actual stack (as found)

| Area | Finding |
|---|---|
| Language | Python 3.11+ (`pyproject.toml`); local interpreter is 3.13.4 ARM64 |
| UI | PySide6 desktop app (`src/aura/ui/*`), dark QSS theme |
| Persistence | SQLite (`src/aura/storage/db.py`) in the platform data dir |
| Config | JSON via `platformdirs` (`src/aura/core/config.py`) |
| AI | Provider adapters: Ollama (local), OpenAI-compatible/llama.cpp, Anthropic |
| Agent | `src/aura/agent/runtime.py` with Code/Plan/Ask/Debug modes and approval gating |
| Tools | `src/aura/tools/agent_tools.py`, workspace-sandboxed |
| Tests | pytest, 82 tests under `tests/` |
| Package manager | pip / setuptools (`pyproject.toml` only, no lockfile) |
| Frontend build | None (no bundler, no `package.json`) |

## 2. Deployment-specific findings

The repository contains **no** deployment artifacts. Verified absent:
`.github/workflows`, `Dockerfile`, `docker-compose.yml`, `k8s/`, `vercel.json`,
`fly.toml`, `Procfile`, `scripts/` (before this change), release/publish scripts.

Deployment intent existed only in documentation:

| File | Deployment content |
|---|---|
| `PROJECT_STRUCTURE.md` | Lists `.github/workflows/ci.yml` and `package-windows-arm64.yml`, plus `scripts/package_windows.ps1` — none of these files exist |
| `SYSTEM_ARCHITECTURE.md` §12 | PyInstaller/Nuitka packaging and installer guidance |
| `TECHNICAL_DECISIONS.md` TD-024 / TD-025 | Windows ARM64 packaging pipeline and installer decisions |
| `DEVELOPMENT_ROADMAP.md` Phase 10 | Packaging and release phase |
| `docs/INTEGRATION_PLAN.md` §5 | Marked installer as out of scope already |

Stray file: `nul` (0 bytes, Windows shell artifact). Removed.

## 3. Classification

| Component | Class | Action |
|---|---|---|
| PySide6 UI, editor, explorer, terminal, Git panel | Required for local operation | Keep |
| Agent runtime, tool dispatcher, approvals, SQLite storage | Required for local operation | Keep |
| Ollama / llama.cpp / OpenAI-compatible / Anthropic adapters | Useful for local development | Keep; remote ones optional |
| `pytest`, `ruff`, `pytest-qt` | Useful for local development | Keep (dev extras) |
| Config in `%APPDATA%` | Shared local/production | Keep, now overridable by env |
| Packaging/installer guidance | Deployment-only | Disable: docs updated, no build pipeline added |
| CI workflow references | Deployment-only (and never present) | Removed from docs |
| `scripts/package_windows.ps1` reference | Deployment-only (never present) | Removed from docs |
| `nul` | Unnecessary | Deleted |

## 4. Gaps for local-only use (fixed in this change)

1. No local dev entry point with restart-on-save.
2. No lint/test/clean helper and no documented local quality gate.
3. Config paths fixed to `%APPDATA%`, so a checkout could not be self-contained.
4. No `.env.example`; model env overrides existed in no code path.
5. Docs described packaging/release as required phases.
6. Settings were split between a dialog and model picker; inert settings included
   context length, streaming and minimap options.
7. Theme used a bright VS Code blue status bar and heavy chrome.
8. `ruff check .` failed on 78 findings, mostly line length and imports.

## 5. Not changed on purpose

- SQLite schema and storage layer (existing user data must keep working).
- Approval gating and deny patterns (safety stays on).
- Provider adapters and agent loop (working functionality).
- No new cloud dependency, no Docker, no lockfile format change.
