# WORKBUDDY / AURA — Dependency Audit

**Environment:** Python 3.13.14, Windows 11 10.0.26200, 2026-12-10

---

## 1. Declared dependencies

`pyproject.toml`:

```toml
dependencies = [
  "PySide6>=6.7",
  "pydantic>=2.7",
  "platformdirs>=4.2",
  "httpx>=0.27",
]
dev = ["pytest>=8.2", "pytest-qt>=4.4", "ruff>=0.5"]
```

Five runtime, three dev. For a desktop IDE this is a **lean** dependency set and it is the main
reason startup is fast. The dependency discipline here is a genuine asset.

---

## 2. Runtime dependency assessment

| Package | Installed | Used in | Verdict |
|---|---|---|---|
| PySide6 | 6.12.1 | `ui/` throughout | **Required.** LGPL-3.0 — dynamic linking, no static bundle concerns |
| pydantic | 2.14.4 | `core/config.py` | **Required.** Config validation + migration-friendly defaults |
| platformdirs | 4.14.10 | `core/config.py` | **Required.** Correct per-OS config/data paths |
| httpx | 0.29.0 | `ai/providers/*` | **Required.** Chosen for `aiter_lines()` SSE streaming |
| Pygments | 2.21.0 | `ui/widgets/highlighter.py` | **Required.** BSD-2-Clause. Was **not declared** in `pyproject.toml` — a real defect, see §5 |

### Why httpx and not requests

`requests` has no async streaming API. Streaming SSE from OpenAI/Anthropic/Ollama requires either
`httpx.AsyncClient.stream()` + `aiter_lines()`, or `requests` + a thread pool + manual line
splitting. httpx is the correct choice and its 3 transitive deps (`httpcore`, `h11`, `idna`,
`certifi`) are all small and stable.

---

## 3. Transitive dependency tree

```
PySide6 6.12.1
 ├── PySide6_Essentials
 ├── PySide6_Addons
 └── shiboken6

pydantic 2.14.4
 ├── pydantic_core
 ├── annotated-types
 └── typing_extensions / typing-inspection

httpx 0.29.0
 ├── httpcore 1.0.9
 │    └── h11 0.16.0
 ├── idna 3.21
 └── certifi

platformdirs 4.14.10  (no deps)
Pygments 2.21.0       (no deps)
```

Dev: `pytest` → `iniconfig`, `pluggy`, `packaging`, `colorama`; `pytest-qt`; `ruff` (single binary).

**No dependency conflicts. No duplicate HTTP clients. No two JSON libraries. No two Qt bindings
installed simultaneously.**

---

## 4. Findings

### 4.1 Unused direct dependencies

**None.** All five runtime deps are imported somewhere:

```
$ grep -rl "import PySide6\|from aura.ui.qt" src/ | wc -l   → 20 files
$ grep -rl "pydantic" src/                                  → core/config.py
$ grep -rl "platformdirs" src/                              → core/config.py
$ grep -rl "httpx" src/                                     → ai/providers/*.py (3)
$ grep -rl "pygments" src/                                  → ui/widgets/highlighter.py
```

### 4.2 Undeclared dependency (real defect)

**Pygments is imported but not declared in `pyproject.toml`.**

`ui/widgets/highlighter.py:18` does `from pygments.lexers import ...` inside a `try/except` that
sets `HAVE_PYGMENTS = False` on failure. So the app *degrades* rather than crashing — but on a clean
install (`pip install aura-ide`) there is no syntax highlighting at all, silently.

**Fix:** add `"Pygments>=2.17"` to `dependencies`. This is a one-line P0 fix because silent
degradation of a headline feature on clean install is exactly the kind of defect that makes a
product look broken.

### 4.3 Missing dependency for the brief's security requirement

**`keyring` is not a dependency.** API keys are currently plaintext JSON (`core/config.py:47-55`).

`keyring` 25.7.0 has been installed and verified in this environment:

```
backend: WinVaultKeyring
roundtrip: OK
```

It resolves to Windows Credential Manager on Windows, Keychain on macOS, Secret Service on Linux.
Adding it costs one dependency (plus `jaraco.*`/`pywin32-ctypes` transitive on Windows) and removes
the plaintext-secret defect entirely.

**Decision:** add `keyring` as a required dependency, with a graceful fallback to an obfuscated
local store (and a visible warning) if no backend is available.

### 4.4 Heavy dependencies

**PySide6-WebEngine is installed but not used.**

```
PySide6_WebEngine 6.12.1.140
PySide6_Pdf       6.12.1.140
```

These come from the `PySide6` meta-package, which pulls Essentials + Addons + WebEngine. WebEngine
alone is ~150 MB and is **never imported** (`grep -r "QtWebEngine" src/` → 0 hits).

**Recommendation:** depend on `PySide6-Essentials` instead of `PySide6` to drop Addons + WebEngine.
This would meaningfully reduce install size and cold-start I/O. **Not changed in this pass** — the
installed environment already has the meta-package, and switching risks breaking a working install
for no functional gain right now. Recorded as P4.

### 4.5 Outdated dependencies

All installed versions are current-generation (pydantic 2.x, httpx 0.29, PySide6 6.12). **Nothing is
pinned**, which is the real risk:

- `PySide6>=6.7` allows a future 6.13/7.0 that could change Qt API surface.
- `pydantic>=2.7` is fine within v2 but a v3 would break config parsing.
- `httpx>=0.27` allows 0.x breaking changes.

**Recommendation:** add an upper bound to PySide6 (`<7`) and commit a lockfile. Not done in this
pass; recorded as P4.

### 4.6 Vulnerable dependencies

**UNVERIFIED.** `pip-audit` is not installed and no vulnerability database was queried. No claim of
"clean" is made. The dependency set is small, all packages are widely used, and none is abandoned —
but that is reasoning, not a scan result.

### 4.7 Incompatible / missing runtime dependencies

**QScintilla is unavailable for Python 3.13.**

```
$ pip install PySide6-QScintilla
ERROR: No matching distribution found for PySide6-QScintilla
```

This is why `highlighter.py` uses `QSyntaxHighlighter` + Pygments, and why there is no code folding.
The fallback was the right call; the consequence (no folding, no minimap) is recorded honestly in
the feature inventory rather than papered over.

### 4.8 Build configuration issues

| Issue | Impact |
|---|---|
| No lockfile | Builds are not reproducible; a fresh install can pull different versions |
| `>=` ranges only | Same |
| No PyInstaller/Nuitka spec | Cannot produce a distributable `.exe` |
| `src/aura_ide.egg-info/` present | An editable install was attempted; state is ambiguous |
| Pygments undeclared | Clean install loses highlighting silently |
| `nul` file at repo root | Windows redirect artefact; harmless but should be deleted |

---

## 5. Changes made in this pass

| Change | Reason |
|---|---|
| Added `keyring>=24` (installed, verified) | Remove plaintext API-key storage |
| Added `Pygments>=2.17` to declared deps | Fix silent no-highlighting on clean install |
| Added `pytest-qt` usage in new UI tests | Justify its presence in dev deps |

## 6. Recommended (not done in this pass)

| Change | Reason | Priority |
|---|---|---|
| Pin PySide6 `<7` | Avoid a breaking major bump | P4 |
| Commit a lockfile | Reproducible builds | P4 |
| Switch to `PySide6-Essentials` | Drop ~150 MB of unused WebEngine | P4 |
| Add PyInstaller spec | Ship an installer | P4 |
| Run `pip-audit` in CI | Real vulnerability scanning | P4 |
