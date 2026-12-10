# KALI IDE

**Your AI. Your Code. Your Control.**

A local-only, agent-first desktop coding environment built with Python and PySide6.
It runs entirely on your machine. There is no hosting, server, container or CI step.

## Quick start

```powershell
python -m pip install -e .[dev]
python scripts/dev.py
```

Or run the app without the dev helper:

```powershell
python -m aura
```

The `aura` package name and the `%APPDATA%\AURA_IDE` data folder are kept on
purpose, so existing settings and history survive the rename.

## Interface

- Agent workspace is the default view. Repository, terminal, Git and output stay
  hidden until you open them.
- Choose **Kilo CLI** in the Agent selector to run coding tasks in the open
  project. KALI uses Kilo ACP when available to stream structured messages and
  tool activity, load the current project's Kilo session, and show Kilo
  permission requests. **Auto-run tools** is opt-in and asks for confirmation
  for each task. Kilo still runs with its own process permissions; ACP is not a
  sandbox and KALI's file backups do not cover Kilo's changes. Older Kilo
  versions require explicit confirmation before using the legacy text runner.
- Three themes: Dark, Light, System (View → Theme). The choice is saved.
- Shortcuts: `Ctrl+Shift+A` agent, `Ctrl+E` editor, `Ctrl+Shift+E` repository,
  ``Ctrl+` `` terminal, `Ctrl+Shift+P` command palette, `Ctrl+P` quick open.

## Local commands

| Task | Command |
|---|---|
| Run (auto-restart on change) | `python scripts/dev.py` |
| Run (plain) | `python -m aura` |
| Lint + tests + compile check | `python scripts/check.py` |
| Tests | `python -m pytest` |
| Lint | `python -m ruff check .` |
| Clean generated files | `python scripts/clean.py` |

## Local model

No paid API key is required. The default provider is Ollama on loopback
(`http://127.0.0.1:11434`). Install Ollama, pull a model, then pick it in
**Tools → AI Model**. llama.cpp (OpenAI-compatible) and remote providers are optional.

Copy `.env.example` to `.env` only if you want local overrides. All settings have
working defaults.

## Documentation

- `docs/PREMIUM_AI_CODING_IDE_ROADMAP.md` — current project assessment and prioritized premium-IDE roadmap.
- `docs/LOCAL_DEVELOPMENT_GUIDE.md` — run, reload, stop, troubleshoot.
- `docs/design/KALI_UI_IMPLEMENTATION_REPORT.md` — UI audit and what changed.
- `docs/audit/WORKBUDDY_LOCAL_ONLY_AUDIT.md` — local-only audit.
- `docs/audit/WORKBUDDY_DEPLOYMENT_REMOVAL_REPORT.md` — deployment items removed or disabled.
