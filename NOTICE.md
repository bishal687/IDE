# NOTICE — Third-Party Attribution

AURA IDE is an independent Python/PySide6 implementation. It does **not** copy source code from
the projects below; it reimplements their documented architecture and user-facing patterns, and
uses the libraries listed under "Runtime dependencies" directly.

## Design references (no code copied)

| Project | License | Copyright |
|---|---|---|
| Kilo Code — https://github.com/Kilo-Org/kilocode | MIT | Copyright (c) Kilo AI |
| Cline — https://github.com/cline/cline | Apache-2.0 | Copyright (c) Cline Bot Inc. |
| Continue — https://github.com/continuedev/continue | Apache-2.0 | Copyright (c) Continue Dev, Inc. |
| OpenCode — https://github.com/sst/opencode | MIT | Copyright (c) SST / OpenCode contributors |
| Roo Code — https://github.com/RooCodeInc/Roo-Code | Apache-2.0 | Copyright (c) Roo Code Inc. |
| Visual Studio Code — https://github.com/microsoft/vscode | MIT | Copyright (c) Microsoft Corporation |

## Runtime dependencies

| Library | License | Use |
|---|---|---|
| PySide6 (Qt for Python) | LGPL-3.0 | GUI toolkit |
| Pydantic | MIT | Configuration models |
| httpx | BSD-3-Clause | HTTP client for model providers |
| platformdirs | MIT | Cross-platform config/data paths |
| Pygments | BSD-2-Clause | Syntax highlighting |

Pygments BSD-2-Clause text:

> Copyright (c) 2006-2025 by the respective authors.
> Redistribution and use in source and binary forms, with or without modification, are permitted
> provided that the copyright notice and this list of conditions are retained.

## External services (not bundled)

- **Ollama** (MIT) — local model server, accessed over HTTP.
- **llama.cpp** (MIT) — local model server, accessed over its OpenAI-compatible HTTP API.
- **git** (GPL-2.0) — invoked as an external process; no linking, no license propagation.
