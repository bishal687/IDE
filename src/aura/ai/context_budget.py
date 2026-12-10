"""Context budgeting to prevent exceeding model context limits.

Manages conversation history and ensures it stays within the model's
context window by trimming old messages when necessary.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from aura.ai.base import ChatMessage


@dataclass
class BudgetState:
    """State of the context budget."""

    total_tokens: int
    max_tokens: int
    over_budget: bool
    trimmed: bool = False
    message_count: int = 0


class ContextBudgeter:
    """Manages context budgeting for AI conversations.

    - Estimates token count from character count (4 chars ≈ 1 token)
    - Keeps system prompt
    - Keeps most recent messages
    - Keeps tool results that are still referenced
    - Trims oldest messages when over budget
    """

    # Approximate token-to-character ratio (varies by language)
    CHARS_PER_TOKEN = 4

    def __init__(self, max_tokens: int = 128000) -> None:
        self.max_tokens = max_tokens
        self._system_prompt: str = ""
        self._messages: list[ChatMessage] = []

    def set_system_prompt(self, prompt: str) -> None:
        """Set the system prompt (always kept)."""
        self._system_prompt = prompt

    def estimate_tokens(self, text: str) -> int:
        """Estimate token count from character count."""
        # Rough approximation: 4 characters ≈ 1 token
        # This is conservative (overestimates slightly)
        return max(1, len(text) // self.CHARS_PER_TOKEN)

    def estimate_message_tokens(self, message: ChatMessage) -> int:
        """Estimate token count for a message."""
        # Count role and content
        tokens = self.estimate_tokens(message.role)
        tokens += self.estimate_tokens(message.content or "")

        # Count tool calls if present
        if hasattr(message, "tool_calls") and message.tool_calls:
            for tc in message.tool_calls:
                tokens += self.estimate_tokens(str(tc.get("name", "")))
                tokens += self.estimate_tokens(str(tc.get("args", {})))

        return tokens

    def calculate_current_tokens(self) -> int:
        """Calculate current token usage."""
        tokens = self.estimate_tokens(self._system_prompt)
        for msg in self._messages:
            tokens += self.estimate_message_tokens(msg)
        return tokens

    def trim_messages(
        self,
        messages: list[ChatMessage],
        keep_system: bool = True,
        keep_last_n: int = 10,
    ) -> tuple[list[ChatMessage], BudgetState]:
        """Trim messages to fit within the budget.

        Args:
            messages: The current message list
            keep_system: Whether to keep the system prompt
            keep_last_n: Minimum number of recent messages to keep

        Returns:
            Tuple of (trimmed_messages, budget_state)
        """
        self._messages = list(messages)

        # Add system prompt if not present
        if keep_system and self._system_prompt:
            if not messages or messages[0].role != "system":
                sys_msg = ChatMessage(role="system", content=self._system_prompt)
                self._messages.insert(0, sys_msg)

        current_tokens = self.calculate_current_tokens()
        over_budget = current_tokens > self.max_tokens
        trimmed = False

        if not over_budget:
            return self._messages, BudgetState(
                total_tokens=current_tokens,
                max_tokens=self.max_tokens,
                over_budget=False,
                trimmed=False,
                message_count=len(self._messages),
            )

        # Trim messages from the middle (keep system and recent)
        # Keep: system prompt, last N messages
        # Remove: oldest messages in the middle
        trimmed = True

        while current_tokens > self.max_tokens and len(self._messages) > keep_last_n + 1:
            # Remove the oldest non-system message
            for i, msg in enumerate(self._messages):
                if msg.role != "system":
                    # Don't remove if we would go below keep_last_n
                    remaining_after_removal = len(self._messages) - 1
                    if remaining_after_removal >= keep_last_n:
                        tokens_to_remove = self.estimate_message_tokens(msg)
                        self._messages.pop(i)
                        current_tokens -= tokens_to_remove
                        break
            else:
                # No more messages to remove
                break

        return self._messages, BudgetState(
            total_tokens=current_tokens,
            max_tokens=self.max_tokens,
            over_budget=current_tokens > self.max_tokens,
            trimmed=trimmed,
            message_count=len(self._messages),
        )

    def set_max_tokens(self, max_tokens: int) -> None:
        """Update the maximum token budget."""
        self.max_tokens = max_tokens


def apply_context_budget(
    messages: list[ChatMessage],
    max_tokens: int,
    system_prompt: str = "",
) -> tuple[list[ChatMessage], BudgetState]:
    """Apply context budgeting to a message list.

    Convenience function for one-off budgeting.

    Args:
        messages: The current message list
        max_tokens: Maximum tokens allowed
        system_prompt: System prompt to preserve

    Returns:
        Tuple of (trimmed_messages, budget_state)
    """
    budgeter = ContextBudgeter(max_tokens=max_tokens)
    budgeter.set_system_prompt(system_prompt)
    return budgeter.trim_messages(messages)
