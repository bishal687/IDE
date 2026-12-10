# AURA IDE — Deployment Removal Report

Only items actually found in this repository are listed. The app was never shipped
with CI, container or hosting files, so most work was removing deployment intent from
documentation and adding a local-only workflow.

| Component | Original configuration | Action | Reason | Local replacement |
|---|---|---|---|---|
| CI workflows | `PROJECT_STRUCTURE.md` listed `.github/workflows/ci.yml` and `package-windows-arm64.yml` | Removed from docs (files never existed) | CI is not needed to run locally | `python scripts/check.py` |
| Release packaging pipeline | `PROJECT_STRUCTURE.md` listed `scripts/package_windows.ps1` | Removed from docs (file never existed) | Installer build is deployment-only | `python scripts/dev.py` / `python -m aura` |
| Packaging guidance | `SYSTEM_ARCHITECTURE.md` §12 (PyInstaller/Nuitka, installer, model download flow) | Section rewritten as local run + local packaging note | Not required for local use | Editable install, `python -m aura` |
| Packaging decisions | `TECHNICAL_DECISIONS.md` TD-024, TD-025 | Marked deferred / out of scope | No distribution target | Local editable install |
| Release phase | `DEVELOPMENT_ROADMAP.md` Phase 10 "Packaging & Release" | Replaced with "Local verification & hardening" | Roadmap should match local-only goal | Local checks and manual smoke test |
| Stray artifact | `nul` (0 bytes) | Deleted | Windows shell leftover, no use | None needed |
| Production env assumptions | None existed; app defaulted to `%APPDATA%` paths and local Ollama | Kept defaults, added env overrides | Local reproducibility | `AURA_CONFIG_DIR`, `AURA_DATA_DIR` |
| Bright production-style chrome | `src/aura/ui/theme/dark.py` (VS Code blue status bar, heavy borders) | Restyled | Requested minimal Qoder/Devin-like UI | Neutral palette, compact spacing, thin borders |

## Verification of local functionality

- Tests: `python -m pytest` — 86 passed, 2 skipped (includes 5 new env/config tests).
- Lint: `python -m ruff check .` — all checks passed after the config change and import fixes.
- Compile: `python -m compileall src scripts` — passes.
- App startup: `python -m aura` stayed running for 8 s with no stderr output.
- UI: captured window image after the restyle shows the neutral, compact theme applied to the
  main window, explorer, editor, agent panel and terminal. Captured with `.freebuff/capture.py`;
  a manual click-through was not done.
- Reload: `python scripts/dev.py` restarted after a `src/` file touch (verified in the launcher log).
- No deployment file, workflow or credential is required to start the app.

## Not removed (deliberately)

- Git integration, testing tools, logs, approval gating, SQLite data.
- Remote provider support: optional, never required.
