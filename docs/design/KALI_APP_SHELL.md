# KALI IDE — Prompt 02: Application Shell

Date: 2026-12-10. Scope: the desktop shell and its contextual sidebar. The agent,
editor, timeline and preview panels keep their existing behaviour.

## Shell structure

```
menu bar
header bar — KALI mark, project picker, search, mode/model chips, sidebar toggle, theme, settings
rail | context sidebar | agent chat | editor tabs | timeline | (preview, hidden by default)
status bar
```

- The rail has one button per workspace: Agent, Editor, Repo, Terminal, Git,
  Preview, Settings. The active button stays checked.
- Selecting a workspace shows its dock, focuses it, and swaps the sidebar page.
- Preview is hidden by default because this build cannot embed a browser. The rail
  button and View menu still open it.
- Every dock can still be closed and reopened from the View menu.

## Dimensions from tokens

| Part | Source | Value |
|---|---|---|
| Rail width and button size | `PANEL["rail"]`, `PANEL["rail_button"]` | 64, 52 |
| Context sidebar | `PANEL["sidebar"]` | 260 |
| Agent chat column | `PANEL["agent"]` | 400 |
| Timeline column | `PANEL["timeline"]` | 300 |
| Preview column | `PANEL["preview"]` | 340 |
| Explorer height request | `PANEL["explorer"]` | 240 |
| Header height | `PANEL["toolbar"]` | 52 |
| Terminal height request | `PANEL["statusbar"] * 7` | 168 |
| Minimum window | `LAYOUT` | 1180 × 680 |

No shell dimension is a literal. Docks get minimum widths from the same tokens, so
Qt cannot shrink the sidebar or chat column below their token size. The window
reapplies the token widths after its first layout pass.

## Contextual sidebar

`ui/widgets/context_sidebar.py` renders one page. The main window builds the
content from live state. Nothing is invented.

| Page | Real data shown | Actions |
|---|---|---|
| Agent | Project root, session mode, agent status, current task title | New task (focus composer), Clear conversation |
| Editor | Project root, open file count, active file, list of open files | Open file…, click a file to focus it |
| Repository | Root, Git branch, changed file count | Open explorer, Open Git |
| Terminal | Working directory, default shell | Focus terminal |
| Preview | Preview URL, embedded-browser status | Focus preview panel |
| Settings | Theme, provider, model | Open settings |

When there is no project, repository or preview URL, the page says so instead of
showing placeholder values.

The sidebar toggles from the header button, the View menu, or `Ctrl+B`.

## Files changed

- `ui/widgets/context_sidebar.py` — new sidebar.
- `ui/widgets/primitives.py` — `SectionHeader` used by the sidebar.
- `ui/widgets/header_bar.py` — token height, sidebar toggle button.
- `ui/main_window.py` — shell wiring, rail switching, token sizes, context pages.
- `ui/theme/tokens.py` — shell panel tokens, checked rail style, context styles.
- `tests/ui/test_shell.py` — shell size, rail state, real context data, toggle.

## Verification

- `python scripts/check.py` — lint, tests and compile pass.
- Tests: 96 passed, 2 skipped, including four new shell tests.
- Dark and light screenshots reviewed at 1500 × 930. They show the rail active
  state, the Editor context page with the real project path and open file, and the
  unchanged agent, timeline and preview panels.
- Preview stays honest: it reports that no embedded browser is available.

## Not in this stage

Prompts 03–15. No automation or history entries were added to the rail because no
services for them exist yet.
