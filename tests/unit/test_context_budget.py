"""Tests for context budgeting."""
from aura.ai.base import ChatMessage
from aura.ai.context_budget import BudgetState, ContextBudgeter, apply_context_budget


def test_estimate_tokens():
    """Test token estimation."""
    budgeter = ContextBudgeter()

    # Character-based estimation
    assert budgeter.estimate_tokens("hello") == 1
    assert budgeter.estimate_tokens("hello world") == 2
    assert budgeter.estimate_tokens("a" * 100) == 25


def test_estimate_message_tokens():
    """Test message token estimation."""
    budgeter = ContextBudgeter()

    msg = ChatMessage(role="user", content="hello world")
    tokens = budgeter.estimate_message_tokens(msg)
    assert tokens > 0


def test_calculate_current_tokens():
    """Test calculating current token usage."""
    budgeter = ContextBudgeter()
    budgeter.set_system_prompt("You are a helpful assistant.")

    messages = [
        ChatMessage(role="user", content="Hello"),
        ChatMessage(role="assistant", content="Hi there"),
    ]

    budgeter._messages = messages
    tokens = budgeter.calculate_current_tokens()
    assert tokens > 0


def test_trim_messages_no_budget_needed():
    """Test that messages aren't trimmed when under budget."""
    budgeter = ContextBudgeter(max_tokens=10000)
    budgeter.set_system_prompt("System prompt")

    messages = [
        ChatMessage(role="user", content="Hello"),
        ChatMessage(role="assistant", content="Hi"),
    ]

    trimmed, state = budgeter.trim_messages(messages)

    assert len(trimmed) == 3  # system + 2 messages
    assert state.over_budget is False
    assert state.trimmed is False


def test_trim_messages_over_budget():
    """Test that messages are trimmed when over budget."""
    budgeter = ContextBudgeter(max_tokens=50)
    budgeter.set_system_prompt("System prompt")

    # Create messages that will exceed the budget
    long_text = "This is a long message that will consume many tokens. " * 10
    messages = [
        ChatMessage(role="user", content=long_text),
        ChatMessage(role="assistant", content=long_text),
        ChatMessage(role="user", content=long_text),
        ChatMessage(role="assistant", content=long_text),
        ChatMessage(role="user", content=long_text),
        ChatMessage(role="assistant", content=long_text),
    ]

    trimmed, state = budgeter.trim_messages(messages, keep_last_n=2)

    assert state.over_budget is False or len(trimmed) <= 3  # system + 2 recent
    assert state.trimmed is True


def test_apply_context_budget():
    """Test the convenience function."""
    messages = [
        ChatMessage(role="user", content="Hello"),
        ChatMessage(role="assistant", content="Hi"),
    ]

    trimmed, state = apply_context_budget(
        messages,
        max_tokens=10000,
        system_prompt="You are helpful",
    )

    assert len(trimmed) == 3  # system + 2 messages
    assert isinstance(state, BudgetState)


def test_keep_system_prompt():
    """Test that system prompt is preserved."""
    budgeter = ContextBudgeter(max_tokens=1000)
    budgeter.set_system_prompt("Important system instructions")

    messages = [
        ChatMessage(role="user", content="Hello"),
    ]

    trimmed, _ = budgeter.trim_messages(messages, keep_system=True)

    assert trimmed[0].role == "system"
    assert trimmed[0].content == "Important system instructions"


def test_set_max_tokens():
    """Test updating max tokens."""
    budgeter = ContextBudgeter(max_tokens=1000)
    assert budgeter.max_tokens == 1000

    budgeter.set_max_tokens(2000)
    assert budgeter.max_tokens == 2000


def test_budget_state():
    """Test BudgetState dataclass."""
    state = BudgetState(
        total_tokens=1000,
        max_tokens=10000,
        over_budget=False,
        trimmed=False,
        message_count=5,
    )

    assert state.total_tokens == 1000
    assert state.max_tokens == 10000
    assert state.over_budget is False
    assert state.trimmed is False
    assert state.message_count == 5
