"""Command approval policy engine.

Classifies shell commands and determines approval decisions based on
permission mode, workspace trust, and allow/deny lists.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from enum import Enum
from typing import Any, Literal


class CommandClass(Enum):
    """Classification of a shell command by risk level."""

    READ_ONLY = "read_only"
    WRITE_LOCAL = "write_local"
    NETWORK = "network"
    DESTRUCTIVE = "destructive"
    BLOCKED = "blocked"


class ApprovalDecision(Enum):
    """Final decision on whether to execute a command."""

    ALLOW = "allow"
    ASK = "ask"
    DENY = "deny"


@dataclass
class DecisionResult:
    """Result of policy evaluation for a command."""

    decision: ApprovalDecision
    command_class: CommandClass
    reason: str
    matched_rule: str | None = None


# -- Blocked patterns (never allowed) ---------------------------------------
_BLOCKED_PATTERNS = [
    # System destruction
    r"rm\s+-rf\s+/",
    r"rm\s+-rf\s+~",
    r"rm\s+-fr\s+/",
    r"rm\s+-[a-z]*r[a-z]*\s+[/~]",
    r"rm\s+-rf\s+\.\.",
    r"rm\s+-rf\s+\./",
    r"del\s+/f/s/q\s+C:\\",
    r"del\s+/f/s/q\s+\\",
    r"format\s+[A-Za-z]:",
    r"mkfs",
    r"dd\s+of=/dev/",
    # Fork bombs
    r":\(\)\{\s*:\|:&\s*};:",
    r"fork\s*\(\)\s*while\s*true",
    # Pipe to shell (execute arbitrary code from network)
    r"curl.*\|\s*sh",
    r"wget.*\|\s*bash",
    r"curl.*\|\s*bash",
    r"wget.*\|\s*sh",
    # Writes to sensitive directories
    r">.*\.ssh/",
    r">.*\.aws/",
    r">.*\.config/gcloud/",
    r">.*\.kube/",
    r"echo.*>>.*\.ssh/",
    r"echo.*>>.*\.aws/",
]


# -- Destructive patterns (always ask) ------------------------------------
_DESTRUCTIVE_PATTERNS = [
    r"rm\s+-r",
    r"rm\s+-f",
    r"rmdir",
    r"git\s+reset\s+--hard",
    r"git\s+clean\s+-fd",
    r"git\s+push\s+--force",
    r"git\s+push\s+-f",
    r"drop\s+table",
    r"truncate\s+table",
    r"DROP\s+TABLE",
    r"TRUNCATE",
    r"shutil\.rmtree",
]


# -- Network patterns (external communication) ---------------------------
_NETWORK_PATTERNS = [
    r"curl",
    r"wget",
    r"pip\s+install",
    r"pip3\s+install",
    r"npm\s+install",
    r"yarn\s+add",
    r"pnpm\s+install",
    r"git\s+push",
    r"git\s+pull",
    r"git\s+fetch",
    r"git\s+clone",
    r"svn\s+(checkout|co)",
    r"hg\s+(clone|pull)",
]


# -- Write local patterns (file modifications) ---------------------------
_WRITE_LOCAL_PATTERNS = [
    r"git\s+add",
    r"git\s+commit",
    r"mkdir",
    r"touch",
    r"mv\s+",
    r"cp\s+",
    r"echo\s+.*>",
    r"cat\s+.*>",
    r"tee\s+",
    r"rsync",
]


# -- Read only patterns (safe to auto-approve) ---------------------------
_READ_ONLY_PATTERNS = [
    r"git\s+status",
    r"git\s+log",
    r"git\s+diff",
    r"git\s+show",
    r"git\s+branch",
    r"ls",
    r"dir",
    r"cat\s",
    r"less",
    r"more",
    r"head",
    r"tail",
    r"pwd",
    r"cd\s",
    r"python\s+-m\s+pytest",
    r"pytest",
    r"ruff",
    r"black",
    r"mypy",
    r"flake8",
    r"eslint",
    r"prettier",
]


# -- Secret patterns for redaction ---------------------------------------
_SECRET_PATTERNS = [
    r"sk-[a-zA-Z0-9_-]{20,}",  # OpenAI-style keys
    r"sk-ant-[a-zA-Z0-9_-]{10,}",  # Anthropic-style keys
    r"ghp_[a-zA-Z0-9]{36}",  # GitHub PAT
    r"ghs_[a-zA-Z0-9]{36}",  # GitHub App token
    r"AKIA[0-9A-Z]{16}",  # AWS access key
    r"AIza[0-9A-Za-z_-]{35}",  # Google API key
    r"xoxb-[a-zA-Z0-9-]{10,}",  # Slack bot token
    r"Bearer\s+[a-zA-Z0-9\-._~+/]+",  # Bearer tokens
    r"api[_-]?key\s*[:=]\s*['\"]?[a-zA-Z0-9\-._~+/]+",
    r"password\s*[:=]\s*['\"]?[^\s'\"]+",
    r"(?s)-----BEGIN [A-Z ]*PRIVATE KEY-----.*?-----END [A-Z ]*PRIVATE KEY-----",
]


def classify_command(cmd: str) -> CommandClass:
    """Classify a shell command by its risk level.

    Returns the highest-risk class that matches any pattern.
    """
    cmd_lower = cmd.lower().strip()

    # Check blocked first (highest priority)
    for pattern in _BLOCKED_PATTERNS:
        if re.search(pattern, cmd_lower, re.IGNORECASE):
            return CommandClass.BLOCKED

    # Check destructive
    for pattern in _DESTRUCTIVE_PATTERNS:
        if re.search(pattern, cmd_lower, re.IGNORECASE):
            return CommandClass.DESTRUCTIVE

    # Check network
    for pattern in _NETWORK_PATTERNS:
        if re.search(pattern, cmd_lower, re.IGNORECASE):
            return CommandClass.NETWORK

    # Check write local
    for pattern in _WRITE_LOCAL_PATTERNS:
        if re.search(pattern, cmd_lower, re.IGNORECASE):
            return CommandClass.WRITE_LOCAL

    # Check read only
    for pattern in _READ_ONLY_PATTERNS:
        if re.search(pattern, cmd_lower, re.IGNORECASE):
            return CommandClass.READ_ONLY

    # Default to write local (conservative)
    return CommandClass.WRITE_LOCAL


def redact_secrets(text: str) -> str:
    """Redact secret patterns from text.

    Replaces detected secrets with [REDACTED] markers.
    """
    result = text
    for pattern in _SECRET_PATTERNS:
        result = re.sub(pattern, "[REDACTED]", result, flags=re.IGNORECASE)
    return result


def redact_args(value: Any) -> Any:
    """Recursively redact secret-looking strings inside tool arguments."""
    if isinstance(value, dict):
        return {key: redact_args(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [redact_args(item) for item in value]
    if isinstance(value, str):
        return redact_secrets(value)
    return value


class ApprovalPolicy:
    """Policy engine for command approval decisions.

    Modes:
    - ALWAYS_ASK: Every command requires user approval
    - AUTO_TRUSTED: Auto-approve READ_ONLY, ask for others
    - AUTO_WORKSPACE: Auto-approve READ_ONLY and WRITE_LOCAL on trusted workspaces
    - DENY_UNTRUSTED: Deny all commands on untrusted workspaces
    """

    def __init__(
        self,
        mode: Literal["always_ask", "auto_trusted", "auto_workspace", "deny_untrusted"] = "always_ask",
        trusted_workspaces: set[str] | None = None,
        allowlist: list[str] | None = None,
        denylist: list[str] | None = None,
    ) -> None:
        self.mode = mode
        self.trusted_workspaces = trusted_workspaces or set()
        self.allowlist = allowlist or []
        self.denylist = denylist or []

    def evaluate(
        self,
        cmd: str,
        workspace_path: str | None = None,
    ) -> DecisionResult:
        """Evaluate a command against the policy.

        Args:
            cmd: The shell command to evaluate
            workspace_path: Path to the current workspace (for trust check)

        Returns:
            DecisionResult with the final decision and reasoning
        """
        cmd_class = classify_command(cmd)

        # Denylist always wins
        for pattern in self.denylist:
            if re.search(pattern, cmd, re.IGNORECASE):
                return DecisionResult(
                    decision=ApprovalDecision.DENY,
                    command_class=cmd_class,
                    reason="Command matches denylist pattern",
                    matched_rule=pattern,
                )

        # Check allowlist
        for pattern in self.allowlist:
            if re.search(pattern, cmd, re.IGNORECASE):
                return DecisionResult(
                    decision=ApprovalDecision.ALLOW,
                    command_class=cmd_class,
                    reason="Command matches allowlist pattern",
                    matched_rule=pattern,
                )

        # BLOCKED is always denied
        if cmd_class == CommandClass.BLOCKED:
            return DecisionResult(
                decision=ApprovalDecision.DENY,
                command_class=cmd_class,
                reason="Command is blocked by policy (destructive system operation)",
            )

        # Check if workspace is trusted
        is_trusted = workspace_path is not None and workspace_path in self.trusted_workspaces

        # Apply mode-based logic
        if self.mode == "always_ask":
            return DecisionResult(
                decision=ApprovalDecision.ASK,
                command_class=cmd_class,
                reason="Always-ask mode: all commands require approval",
            )

        if self.mode == "auto_trusted":
            if cmd_class == CommandClass.READ_ONLY:
                return DecisionResult(
                    decision=ApprovalDecision.ALLOW,
                    command_class=cmd_class,
                    reason="Auto-trusted mode: read-only command auto-approved",
                )
            return DecisionResult(
                decision=ApprovalDecision.ASK,
                command_class=cmd_class,
                reason="Auto-trusted mode: non-read-only command requires approval",
            )

        if self.mode == "auto_workspace":
            if cmd_class == CommandClass.READ_ONLY:
                return DecisionResult(
                    decision=ApprovalDecision.ALLOW,
                    command_class=cmd_class,
                    reason="Auto-workspace mode: read-only command auto-approved",
                )
            if cmd_class == CommandClass.WRITE_LOCAL and is_trusted:
                return DecisionResult(
                    decision=ApprovalDecision.ALLOW,
                    command_class=cmd_class,
                    reason="Auto-workspace mode: write-local command on trusted workspace",
                )
            return DecisionResult(
                decision=ApprovalDecision.ASK,
                command_class=cmd_class,
                reason="Auto-workspace mode: command requires approval",
            )

        if self.mode == "deny_untrusted":
            if not is_trusted:
                return DecisionResult(
                    decision=ApprovalDecision.DENY,
                    command_class=cmd_class,
                    reason="Deny-untrusted mode: workspace is not trusted",
                )
            if cmd_class == CommandClass.READ_ONLY:
                return DecisionResult(
                    decision=ApprovalDecision.ALLOW,
                    command_class=cmd_class,
                    reason="Deny-untrusted mode: read-only on trusted workspace",
                )
            return DecisionResult(
                decision=ApprovalDecision.ASK,
                command_class=cmd_class,
                reason="Deny-untrusted mode: command requires approval",
            )

        # Fallback
        return DecisionResult(
            decision=ApprovalDecision.ASK,
            command_class=cmd_class,
            reason="Unknown policy mode",
        )

    def set_trusted_workspace(self, workspace_path: str, trusted: bool) -> None:
        """Add or remove a workspace from the trusted set."""
        if trusted:
            self.trusted_workspaces.add(workspace_path)
        elif workspace_path in self.trusted_workspaces:
            self.trusted_workspaces.remove(workspace_path)

    def is_workspace_trusted(self, workspace_path: str) -> bool:
        """Check if a workspace is trusted."""
        return workspace_path in self.trusted_workspaces
