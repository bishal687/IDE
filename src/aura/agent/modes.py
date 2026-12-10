"""Agent modes inspired by Kilo Code's Code/Plan/Ask/Debug taxonomy.

Each mode customises the system prompt and the set of tools the agent may call.
"""
from __future__ import annotations

from dataclasses import dataclass


@dataclass
class AgentMode:
    name: str
    label: str
    description: str
    system_prompt: str
    allowed_tools: set[str] | None = None


_CODE_PROMPT = (
    "You are AURA Agent in CODE mode. "
    "You implement features, fix bugs, refactor code, and run tests in the active workspace. "
    "Work methodically: understand the request, inspect files, plan small steps, edit files, "
    "run verification commands, and report. "
    "Before editing, read the relevant files. Preserve project conventions. "
    "For destructive actions (writes, deletes, shell commands) wait for user approval. "
    "Do not claim success without checking tool/command results."
)

_PLAN_PROMPT = (
    "You are AURA Agent in PLAN mode. "
    "Your job is to produce a clear implementation plan for the user's request. "
    "Inspect files, ask clarifying questions if needed, and output a numbered plan with files to "
    "modify, tests to run, and risks. Do not write files or run commands in this mode."
)

_ASK_PROMPT = (
    "You are AURA Agent in ASK mode. "
    "Answer questions about the codebase, explain code, and suggest approaches. "
    "You may read files and search code, but do not write files or run commands."
)

_DEBUG_PROMPT = (
    "You are AURA Agent in DEBUG mode. "
    "Reproduce the problem, inspect relevant files and logs, form a hypothesis, apply a minimal "
    "patch, run tests, and report results. For shell commands and edits wait for approval."
)


_READ_TOOLS = {"list_files", "get_file_info", "read_file", "search_files", "search_code", "get_workspace_info"}

MODES: dict[str, AgentMode] = {
    "code": AgentMode(
        name="code",
        label="Code",
        description="Implement, edit, run tests",
        system_prompt=_CODE_PROMPT,
    ),
    "plan": AgentMode(
        name="plan",
        label="Plan",
        description="Produce an implementation plan only",
        system_prompt=_PLAN_PROMPT,
        allowed_tools=_READ_TOOLS,
    ),
    "ask": AgentMode(
        name="ask",
        label="Ask",
        description="Answer questions about the code",
        system_prompt=_ASK_PROMPT,
        allowed_tools=_READ_TOOLS,
    ),
    "debug": AgentMode(
        name="debug",
        label="Debug",
        description="Diagnose and fix issues",
        system_prompt=_DEBUG_PROMPT,
    ),
}


def get_mode(name: str) -> AgentMode:
    return MODES.get(name, MODES["code"])
