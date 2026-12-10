# AURA IDE — Local Development Guide

This guide is for running AURA IDE from an IDE on your own computer.
No cloud service, deployment pipeline or production hosting is involved.

## 1. Prerequisites

| Tool | Version | Notes |
|---|---|---|
| Python | 3.11 or newer (tested on 3.13.4, Windows ARM64) | `python --version` |
| pip | Current | `python -m pip --version` |
| Git | Any recent | Optional; used by the Git panel |
| Ollama | Optional | Only for local AI models |

No Node.js, Docker or Kubernetes is required.

## 2. Install dependencies

From the repository root:

```powershell
python -m pip install -e .[dev]
```

This installs the app in editable mode plus local dev tools
(`pytest`, `pytest-qt`, `ruff`, `watchfiles`).

## 3. Configure an AI provider (optional)

The app starts and works as an editor without an AI model.

1. Start Ollama: `ollama serve`
2. Pull a small model: `ollama pull qwen2.5-coder:3b`
3. In AURA IDE open **Tools → AI Model**, choose `ollama`, test the connection, save.

Remote providers (OpenAI, Anthropic, OpenAI-compatible) are optional and need a key.
Put keys in `.env` (`AURA_API_KEY=...`) or the model dialog. `.env` is git-ignored.

## 4. Local data

Defaults (created on first run):

- Config: `%APPDATA%\AURA_IDE\config.json`
- Data: `%LOCALAPPDATA%\AURA_IDE\` (`state.db`)

To keep everything inside the repository, copy `.env.example` to `.env` and set:

```text
AURA_CONFIG_DIR=.local/config
AURA_DATA_DIR=.local/data
```

`.local/` is not part of source; delete it to reset the app.

## 5. Start the app

```powershell
python scripts/dev.py
```

- `scripts/dev.py` watches `src/` and restarts the app when a file is saved.
- `--no-reload` runs once; `--reload` fails if `watchfiles` is missing.
- `python -m aura` starts the app directly, for example from an IDE run button.

Note: this project is a Qt desktop app, so there is no browser hot module
replacement. A save restarts the process in under a few seconds; UI state that is
saved to config (window size, last workspace) comes back automatically.

## 6. Run checks

```powershell
python scripts/check.py      # lint + tests + byte-compile
python -m pytest             # tests only
python -m ruff check .       # lint only
```

There is no static type checker configured for this project. The compile step in
`scripts/check.py` catches syntax and byte-compile errors only. Do not read it as
full type checking.

## 7. Clean generated files

```powershell
python scripts/clean.py --dry-run
python scripts/clean.py
```

It removes `__pycache__`, test/lint caches, `build/`, `dist/` and coverage output.
It never touches source, `.env`, or `.local/` data.

## 8. Stop the app

- With `scripts/dev.py`: press `Ctrl+C`. The child process is terminated and no app
  process is left behind.
- Plain run: close the window.
- If a terminal command is still running, use the Terminal panel's **Stop** button.

## 9. Troubleshooting

| Symptom | Fix |
|---|---|
| `No module named aura` | Run from the repo root, or reinstall: `python -m pip install -e .[dev]` |
| `No module named PySide6` | `python -m pip install -e .` |
| App starts but AI says no models | Start Ollama and pull a model, or set provider/base URL in **Tools → AI Model** |
| Old settings cause odd behaviour | Rename `%APPDATA%\AURA_IDE\config.json`; a broken file falls back to defaults |
| `ConnectError: All connection attempts failed` with Ollama | Install Ollama if needed, start it with `ollama serve`, then install the selected model (default: `ollama pull qwen2.5-coder:3b`). Or choose another provider in **Tools → AI Model**, or select **Kilo CLI** in the Agent selector. Providers are never switched automatically. |
| Slow first start | Qt and Pygments imports; later starts are faster |

All services bind to loopback. Do not expose them to your network.
