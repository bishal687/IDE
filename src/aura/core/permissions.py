"""Local execution permission policy for agent tool calls.

The policy answers one question: should this tool call run immediately, ask the
user, or be refused? It only classifies; the runtime still enforces workspace
scope, timeouts and log records.

Modes
-----
supervised  Read tools run. Every file write, delete and command asks first.
trusted     Ordinary local development runs automatically: reads, edits, file
            creation and normal commands (tests, lint, builds). Deletes, installs,
            privileged commands and deny-pattern matches still ask.
advanced    Everything runs except deny-pattern matches, which still ask.
"""
from __future__ import annotations

import re

from aura.agent.policy import ApprovalDecision, classify_command, redact_secrets

MODES = ("supervised", "trusted", "advanced")
MODE_LABELS = {"supervised": "Supervised", "trusted": "Trusted", "advanced": "Advanced"}

READ_TOOLS = {
    "list_files",
    "get_file_info",
    "read_file",
    "search_files",
    "search_code",
    "get_workspace_info",
    "get_command_output",
}
WRITE_TOOLS = {"write_file", "edit_file"}
EXEC_TOOLS = {"run_command", "run_python", "run_project"}

DEFAULT_DENY_PATTERNS = [
    r"\brm\s+-rf\s+[/~]",
    r"\bformat\b",
    r"\bmkfs\b",
    r"\bdd\s+if=",
    r":\(\)\s*\{.*\};\s*:",
    r"\bshutdown\b",
    r"\bgit\s+push\s+--force",
    r"\bsudo\b",
    r"\bdoas\b",
    r"\brunas\b",
]

INSTALL_PATTERNS = [
    r"\b(pip|pip3)\s+install\b",
    r"\bnpm\s+(i|install|add)\b",
    r"\bpnpm\s+(add|install)\b",
    r"\byarn\s+add\b",
    r"\bcargo\s+install\b",
    r"\bwinget\s+install\b",
    r"\bchoco\s+install\b",
]

_DENY_RE = re.compile("|".join(DEFAULT_DENY_PATTERNS), re.IGNORECASE)
_INSTALL_RE = re.compile("|".join(INSTALL_PATTERNS), re.IGNORECASE)


def normalize_mode(mode: str) -> str:
    return mode if mode in MODES else "supervised"


def command_text(args: dict) -> str:
    for key in ("command", "cmd", "script"):
        value = args.get(key)
        if value:
            return str(value)
    return ""


def is_blocked(command: str, patterns: list[str] | None = None) -> bool:
    if not command:
        return False
    if patterns:
        return any(re.search(p, command, re.IGNORECASE) for p in patterns)
    return bool(_DENY_RE.search(command))


def is_install(command: str) -> bool:
    return bool(_INSTALL_RE.search(command)) if command else False


def decide(mode: str, tool: str, args: dict, deny_patterns: list[str] | None = None) -> str:
    """Return ``allow`` or ``ask`` for this tool call."""
    mode = normalize_mode(mode)
    command = command_text(args)
    blocked = is_blocked(command, deny_patterns)

    if mode == "supervised":
        return "allow" if tool in READ_TOOLS else "ask"

    if mode == "trusted":
        if tool in READ_TOOLS or tool in WRITE_TOOLS:
            return "allow"
        if tool == "delete_file":
            return "ask"
        if tool in EXEC_TOOLS:
            return "ask" if blocked or is_install(command) else "allow"
        return "ask"

    # advanced: broad automation, but never silently run blocked commands
    return "ask" if blocked else "allow"


def describe(mode: str) -> str:
    return {
        "supervised": "Read tools run. Edits, deletes and commands ask first.",
        "trusted": "Edits, file creation and normal commands run. Deletes and installs ask.",
        "advanced": "All tools run. Deny-pattern commands still ask.",
    }.get(normalize_mode(mode), "")


def classify_command_risk(command: str) -> str:
    """Classify a command by risk level using the policy engine.

    Returns: "blocked", "destructive", "network", "write_local", "read_only"
    """
    return classify_command(command).value


def redact_command_secrets(command: str) -> str:
    """Redact secrets from a command string for logging/display."""
    return redact_secrets(command)


def check_command_policy(mode: str, command: str, deny_patterns: list[str] | None = None) -> tuple[str, str]:
    """Check a command against the policy.

    Returns: (decision, reason) where decision is "allow", "ask", or "deny"
    """
    mode = normalize_mode(mode)
    cmd_class = classify_command(command)

    # Blocked commands are always denied
    if cmd_class.value == "blocked":
        return "deny", f"Command is blocked: {command[:100]}"

    # Check deny patterns
    if is_blocked(command, deny_patterns):
        return "ask", "Command matches deny pattern"

    # Apply mode-based logic
    if mode == "supervised":
        # All commands except read-only need approval
        if cmd_class.value == "read_only":
            return "allow", "Read-only command in supervised mode"
        return "ask", "Command requires approval in supervised mode"

    if mode == "trusted":
        # Read-only and write-local allowed, destructive/network ask
        if cmd_class.value in ("read_only", "write_local"):
            return "allow", f"{cmd_class.value} command in trusted mode"
        return "ask", f"{cmd_class.value} command requires approval in trusted mode"

    if mode == "advanced":
        # Everything allowed except blocked (already handled above)
        return "allow", "Command allowed in advanced mode"

    return "ask", "Unknown permission mode"
