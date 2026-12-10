# KALI IDE — Prompt 01: Frontend Audit & Design Foundation

Date: 2026-12-10. Scope: the desktop frontend in `src/aura/ui/`. This stage covers
audit, design tokens and shared primitives only.

## 1. Frontend architecture found

| Area | Reality |
|---|---|
| Platform | Python 3.11+ desktop app, PySide6 (Qt) |
| Frontend build | None. No bundler, no npm, no CSS files, no routes |
| Entry point | `aura/app.py` → `MainWindow` |
| Shell | `QMainWindow` with dock widgets, header `QToolBar`, left nav `QToolBar`, status bar |
| Workspaces | Agent (chat dock), Editor (central tabs), Repository (explorer dock), Terminal (dock), Git (dock), Preview (dock), Output (dock) |
| Styling | `ui/theme/tokens.py` (palette + QSS builder); `ui/theme/dark.py` is a compatibility shim |
| Widgets | Editor, explorer, search, terminal, git, output, chat, activity, preview, header, rail |
| State | `AppState` (config, storage, workspace, agent runtime, usage) |
| Persistence | JSON config + SQLite, paths overridable via env |
| Icons | No icon library installed. The rail uses text glyphs; the KALI mark is an SVG |
| Existing tests | pytest + pytest-qt (92 tests), no browser tests |

## 2. Design problems found

1. The earlier palette was generic. It did not match the KALI reference values.
2. Repeated numeric values (radius, spacing, font sizes) were scattered in the QSS
   strings and in widget code.
3. No shared primitives: panel titles, chips and empty states were rebuilt per widget.
4. No typography or layout token scale; window and rail sizes were literals.
5. No documented breakpoints. The desktop layout is the only layout.
6. Light theme existed but was never part of a formal token contract.

## 3. Tokens implemented (`ui/theme/tokens.py`)

### Palette

| Role | Dark | Light |
|---|---|---|
| App background | `#090B10` | `#F6F7FA` |
| Sidebar | `#0C0F16` | `#FFFFFF` |
| Panel | `#10141D` | `#FFFFFF` |
| Elevated surface | `#151B27` | `#F0F3F8` |
| Hover surface | `#1B2332` | `#E7ECF4` |
| Primary blue | `#3478F6` | `#2563EB` |
| Secondary blue | `#5798FF` | `#3478F6` |
| Success | `#27C978` | `#128A4E` |
| Warning | `#F4B544` | `#A15C00` |
| Error | `#F06464` | `#C62828` |
| Primary text | `#F4F6FA` | `#10141B` |
| Secondary text | `#A3ADBD` | `#5A6472` |
| Muted text | `#687487` | `#8C95A3` |
| Border | `#252D3B` | `#DDE2EA` |

Each palette also carries editor, gutter, current-line, terminal, selection and
syntax colours, so widgets that paint their own surfaces never hardcode values.

### Scales

- `SPACE`: xxs 2 → xxl 24.
- `RADIUS`: xs 3, sm 4, md 6, lg 8, pill.
- `MOTION_MS`: fast 90, normal 140, slow 220.
- `Z`: base 0 → toast 300.
- `PANEL`: rail 64, sidebar 260, context 320, toolbar 52, statusbar 24.
- `LAYOUT`: minimum window 1180 × 680 (fits rail, sidebar, agent and timeline).
- `BREAKPOINTS`: compact 680, tablet 900, laptop 1280, desktop 1600.
- `TYPE_SCALE`: display, title, heading, body, label, caption with size and weight.
- `FONT_STACK` / `MONO_STACK`.
- `theme_contract()` exposes the scales for tests and future layout code.

## 4. Shared primitives (`ui/widgets/primitives.py`)

- `SectionHeader` — uppercase panel title with an optional action.
- `StatusBadge` — chip with idle / busy / done / fail / warn states; styling from QSS.
- `EmptyState` — neutral card with text and an optional action.

`ActivityPanel` and `PreviewPanel` now use these instead of repeating labels and
buttons. The header keeps its own pills because they carry a menu and clicks.

## 5. Theme integration

- `build_qss(theme)` now reads radius, type and font tokens instead of literals.
- Sidebar-coloured chrome: menu bar, header toolbar and navigation rail.
- Panel-coloured content cards: task card, approval card, activity rows,
  empty-state card.
- Theme modes remain Dark / Light / System, saved in config and applied at startup.

### Visual refresh — 2026-12-11

- Restored the documented dark reference palette and tuned editor, terminal,
  chat and status colors to match.
- Improved control hierarchy, keyboard-focus visibility, rail selection,
  dock surfaces, progress bars and disabled states across the Qt stylesheet.
- Replaced malformed navigation glyphs so Automation, Models, History and
  Settings display correctly.

## 6. Verification

- `python -m ruff check .` — all checks passed.
- `python -m pytest` — 92 passed, 2 skipped. New tests assert the palette values,
  the shared scales and theme resolution.
- Screenshots captured for dark and light; both show the new palette in the shell.
- No dependency was added or removed.

## 7. Not done in this stage (by design)

- Prompts 02–15 (shell polish, agent workspace data, timeline persistence, diff
  viewer, permission center, preview, diagnostics, editor upgrades, Git, terminal,
  automation, history, settings, responsive final audit).
- Real responsive layout modes. Breakpoint tokens exist, but Qt desktop windows
  are not resized to phone sizes in this app.
- Icon library. No icon dependency is installed; adding one is a separate decision.
- Embedded browser preview (no Qt WebEngine in this environment).

Next recommended stage: Prompt 02, application shell implementation on top of
these tokens and primitives.
