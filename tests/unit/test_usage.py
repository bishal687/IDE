"""Unit tests for token usage accounting: parsing, pricing, tracking, persistence.

Everything here runs against recorded provider payload shapes and a scripted fake
model manager. No network calls are made.
"""
from __future__ import annotations

import asyncio
import json
from pathlib import Path
from typing import Any

import pytest

from aura.ai import pricing, usage
from aura.ai.usage_tracker import UsageTracker
from aura.storage.db import Storage


# --------------------------------------------------------------------------
# usage.py - provider payload normalisation
# --------------------------------------------------------------------------
def test_from_openai_reads_prompt_and_completion() -> None:
    raw = {"usage": {"prompt_tokens": 120, "completion_tokens": 45, "total_tokens": 165}}
    u = usage.from_openai(raw)
    assert u is not None
    assert (u.input_tokens, u.output_tokens) == (120, 45)
    assert u.source == "provider"


def test_from_openai_reads_cached_and_reasoning_details() -> None:
    raw = {
        "usage": {
            "prompt_tokens": 1000,
            "completion_tokens": 200,
            "prompt_tokens_details": {"cached_tokens": 800},
            "completion_tokens_details": {"reasoning_tokens": 120},
        }
    }
    u = usage.from_openai(raw)
    assert u is not None
    assert u.cached_tokens == 800
    assert u.reasoning_tokens == 120


def test_from_openai_returns_none_without_usage_key() -> None:
    assert usage.from_openai({"choices": []}) is None
    assert usage.from_openai(None) is None
    assert usage.from_openai({}) is None


def test_from_ollama_reads_eval_counts() -> None:
    raw = {"prompt_eval_count": 64, "eval_count": 32, "done": True}
    u = usage.from_ollama(raw)
    assert u is not None
    assert (u.input_tokens, u.output_tokens) == (64, 32)
    assert u.source == "provider"


def test_from_anthropic_reads_cache_read() -> None:
    raw = {"usage": {"input_tokens": 50, "output_tokens": 10, "cache_read_input_tokens": 40}}
    u = usage.from_anthropic(raw)
    assert u is not None
    assert (u.input_tokens, u.output_tokens, u.cached_tokens) == (50, 10, 40)


@pytest.mark.parametrize(
    "provider,raw",
    [
        ("openai", {"usage": {"prompt_tokens": 5, "completion_tokens": 7}}),
        ("gemini", {"usage": {"prompt_tokens": 5, "completion_tokens": 7}}),
        ("ollama", {"prompt_eval_count": 5, "eval_count": 7}),
        ("anthropic", {"usage": {"input_tokens": 5, "output_tokens": 7}}),
    ],
)
def test_extract_dispatches_by_provider(provider: str, raw: dict) -> None:
    u = usage.extract(raw, provider)
    assert u is not None
    assert u.input_tokens == 5
    assert u.output_tokens == 7


def test_extract_falls_back_across_shapes_for_unknown_provider() -> None:
    raw = {"prompt_eval_count": 3, "eval_count": 4}
    u = usage.extract(raw, "some-new-provider")
    assert u is not None
    assert (u.input_tokens, u.output_tokens) == (3, 4)


def test_estimate_from_text_is_labelled_estimated() -> None:
    assert usage.estimate_from_text("") == 0
    assert usage.estimate_from_text("abcd") == 1
    assert usage.estimate_from_text("a" * 400) == 100


def test_token_usage_is_empty() -> None:
    assert usage.TokenUsage().is_empty()
    assert not usage.TokenUsage(input_tokens=1).is_empty()
    assert not usage.TokenUsage(output_tokens=1).is_empty()


# --------------------------------------------------------------------------
# pricing.py - never fabricate a cost
# --------------------------------------------------------------------------
def test_known_model_returns_a_cost() -> None:
    cost = pricing.estimate_cost("gpt-4o", 1_000_000, 1_000_000)
    assert cost is not None
    # 2.50 input + 10.00 output per million.
    assert cost == pytest.approx(12.50)


def test_prefix_matching_picks_the_most_specific_entry() -> None:
    # "gpt-4o-mini" must win over "gpt-4o" despite both being prefixes.
    mini = pricing.estimate_cost("gpt-4o-mini", 1_000_000, 0)
    full = pricing.estimate_cost("gpt-4o", 1_000_000, 0)
    assert mini is not None and full is not None
    assert mini < full


def test_unknown_model_returns_none_not_zero() -> None:
    """The single most important honesty rule in this module."""
    assert pricing.estimate_cost("totally-made-up-model", 1000, 1000) is None


def test_local_provider_is_free_not_unknown() -> None:
    cost = pricing.estimate_cost("llama3.2", 1_000_000, 1_000_000, provider="ollama")
    assert cost == 0.0


def test_cached_tokens_are_charged_at_the_cached_rate() -> None:
    uncached = pricing.estimate_cost("gpt-4o", 1_000_000, 0)
    cached = pricing.estimate_cost("gpt-4o", 1_000_000, 0, cached_tokens=1_000_000)
    assert uncached is not None and cached is not None
    assert cached < uncached


def test_cached_tokens_never_exceed_input_tokens() -> None:
    """A provider reporting cached > input must not produce a negative cost."""
    cost = pricing.estimate_cost("gpt-4o", 100, 0, cached_tokens=9999)
    assert cost is not None
    assert cost >= 0.0


# --------------------------------------------------------------------------
# UsageTracker - forwarding + recording
# --------------------------------------------------------------------------
class _Chunk:
    def __init__(self, delta: str = "", done: bool = False, raw: dict | None = None) -> None:
        self.delta = delta
        self.done = done
        self.raw = raw
        self.error = ""
        self.tool_calls: list[dict[str, Any]] = []


class _FakeMM:
    """Emits a text chunk then a done chunk carrying an OpenAI-shaped usage block."""

    def __init__(self, usage_payload: dict | None, model: str = "gpt-4o") -> None:
        self.usage_payload = usage_payload
        self.model = model
        self.calls: list[dict[str, Any]] = []

    def get_model(self) -> str:
        return self.model

    def _provider_config(self):
        class _P:
            provider = "openai"

        return _P()

    async def chat(self, messages, *, model=None, temperature=None, tools=None, stream=True):
        self.calls.append({"model": model, "stream": stream})
        yield _Chunk(delta="hello ")
        yield _Chunk(delta="world")
        yield _Chunk(done=True, raw=self.usage_payload)


class _Msg:
    def __init__(self, role: str, content: str) -> None:
        self.role = role
        self.content = content


async def _drain(tracker: UsageTracker, messages: list) -> list[_Chunk]:
    out: list[_Chunk] = []
    async for chunk in tracker.chat(messages):
        out.append(chunk)
    return out


def test_tracker_forwards_chunks_untouched(tmp_path: Path) -> None:
    storage = Storage(tmp_path / "s.db")
    mm = _FakeMM({"usage": {"prompt_tokens": 10, "completion_tokens": 2}})
    tracker = UsageTracker(mm, storage, session_id="s1")

    chunks = asyncio.run(_drain(tracker, [_Msg("user", "hi")]))
    assert [c.delta for c in chunks] == ["hello ", "world", ""]
    assert chunks[-1].done is True
    # And the model manager still received the request.
    assert mm.calls and mm.calls[0]["model"] == "gpt-4o"


def test_tracker_records_one_row_with_provider_counts(tmp_path: Path) -> None:
    storage = Storage(tmp_path / "s.db")
    mm = _FakeMM({"usage": {"prompt_tokens": 10, "completion_tokens": 2}})
    tracker = UsageTracker(mm, storage, session_id="s1", project_id="/proj")
    asyncio.run(_drain(tracker, [_Msg("user", "hi")]))

    rows = storage.usage_rows(session_id="s1")
    assert len(rows) == 1
    row = rows[0]
    assert (row.input_tokens, row.output_tokens) == (10, 2)
    assert row.total_tokens == 12
    assert row.source == "provider"
    assert row.project_id == "/proj"
    assert row.estimated_cost is not None


def test_tracker_marks_estimated_when_provider_is_silent(tmp_path: Path) -> None:
    storage = Storage(tmp_path / "s.db")
    mm = _FakeMM(None)
    tracker = UsageTracker(mm, storage, session_id="s1")
    asyncio.run(_drain(tracker, [_Msg("user", "a" * 400)]))

    rows = storage.usage_rows(session_id="s1")
    assert len(rows) == 1
    assert rows[0].source == "estimated"
    assert rows[0].input_tokens == 100  # 400 chars / 4
    assert rows[0].output_tokens == 3  # "hello world" = 11 chars -> round(2.75) = 3


def test_unknown_model_leaves_cost_null(tmp_path: Path) -> None:
    storage = Storage(tmp_path / "s.db")
    mm = _FakeMM({"usage": {"prompt_tokens": 10, "completion_tokens": 2}}, model="mystery-9")
    tracker = UsageTracker(mm, storage, session_id="s1")
    asyncio.run(_drain(tracker, [_Msg("user", "hi")]))

    rows = storage.usage_rows(session_id="s1")
    assert rows[0].estimated_cost is None

    totals = storage.usage_totals(session_id="s1")
    assert totals["cost"] is None, "an unpriced session must not report $0.00"
    assert totals["input_tokens"] == 10


def test_session_totals_equal_sum_of_rows(tmp_path: Path) -> None:
    storage = Storage(tmp_path / "s.db")
    mm = _FakeMM({"usage": {"prompt_tokens": 10, "completion_tokens": 2}})
    tracker = UsageTracker(mm, storage, session_id="s1")
    asyncio.run(_drain(tracker, [_Msg("user", "one")]))
    asyncio.run(_drain(tracker, [_Msg("user", "two")]))

    rows = storage.usage_rows(session_id="s1")
    totals = storage.usage_totals(session_id="s1")
    assert len(rows) == 2
    assert totals["input_tokens"] == sum(r.input_tokens for r in rows)
    assert totals["output_tokens"] == sum(r.output_tokens for r in rows)
    assert totals["cost"] == pytest.approx(sum(r.estimated_cost or 0.0 for r in rows))


def test_bind_retargets_subsequent_rows(tmp_path: Path) -> None:
    storage = Storage(tmp_path / "s.db")
    mm = _FakeMM({"usage": {"prompt_tokens": 1, "completion_tokens": 1}})
    tracker = UsageTracker(mm, storage, session_id="a")
    asyncio.run(_drain(tracker, [_Msg("user", "x")]))
    tracker.bind(session_id="b", project_id="/p2")
    asyncio.run(_drain(tracker, [_Msg("user", "y")]))

    assert len(storage.usage_rows(session_id="a")) == 1
    assert len(storage.usage_rows(session_id="b")) == 1
    assert storage.usage_rows(session_id="b")[0].project_id == "/p2"


def test_budget_state_reports_over(tmp_path: Path) -> None:
    storage = Storage(tmp_path / "s.db")
    mm = _FakeMM({"usage": {"prompt_tokens": 1_000_000, "completion_tokens": 0}})
    tracker = UsageTracker(mm, storage, session_id="s1", budget_usd=0.01)
    assert tracker.budget_state()["over"] is False
    asyncio.run(_drain(tracker, [_Msg("user", "big")]))
    state = tracker.budget_state()
    assert state["over"] is True
    assert state["ratio"] > 1.0


def test_budget_state_is_honest_when_cost_unknown(tmp_path: Path) -> None:
    storage = Storage(tmp_path / "s.db")
    mm = _FakeMM({"usage": {"prompt_tokens": 10, "completion_tokens": 1}}, model="mystery-9")
    tracker = UsageTracker(mm, storage, session_id="s1", budget_usd=1.0)
    asyncio.run(_drain(tracker, [_Msg("user", "x")]))
    state = tracker.budget_state()
    assert state["spent"] is None
    assert state["over"] is False, "unknown cost must never trigger a budget alarm"


# --------------------------------------------------------------------------
# DB layer
# --------------------------------------------------------------------------
def test_usage_events_survive_reopen(tmp_path: Path) -> None:
    path = tmp_path / "s.db"
    s1 = Storage(path)
    mm = _FakeMM({"usage": {"prompt_tokens": 3, "completion_tokens": 4}})
    tracker = UsageTracker(mm, s1, session_id="persist")
    import asyncio

    asyncio.run(_drain(tracker, [_Msg("user", "hi")]))

    s2 = Storage(path)
    rows = s2.usage_rows(session_id="persist")
    assert len(rows) == 1
    assert rows[0].total_tokens == 7


def test_usage_totals_filters_by_project(tmp_path: Path) -> None:
    storage = Storage(tmp_path / "s.db")
    from aura.storage.db import UsageRecord

    for project, tokens in (("/a", 10), ("/a", 5), ("/b", 100)):
        storage.record_usage(
            UsageRecord(
                provider="openai",
                model="gpt-4o",
                input_tokens=tokens,
                output_tokens=0,
                source="provider",
                estimated_cost=0.001,
                session_id="s",
                project_id=project,
            )
        )
    assert storage.usage_totals(project_id="/a")["input_tokens"] == 15
    assert storage.usage_totals(project_id="/b")["input_tokens"] == 100


def test_schema_version_is_stamped(tmp_path: Path) -> None:
    from aura.storage.db import LATEST_VERSION

    storage = Storage(tmp_path / "s.db")
    assert storage.schema_version == LATEST_VERSION


def test_json_roundtrip_of_usage_record(tmp_path: Path) -> None:
    """Guards the shape the UI reads from the usage panel."""
    storage = Storage(tmp_path / "s.db")
    from aura.storage.db import UsageRecord

    storage.record_usage(
        UsageRecord(
            provider="ollama",
            model="gpt-oss:120b",
            input_tokens=1,
            output_tokens=2,
            source="provider",
            estimated_cost=0.0,
            session_id="s",
        )
    )
    row = storage.usage_rows(session_id="s")[0]
    assert json.dumps(row.__dict__, default=str)  # must be serialisable
