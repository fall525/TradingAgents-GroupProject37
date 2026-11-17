"""Send-time context compaction X-1 (REQ-COST-001).

``compact_for_send(messages)`` shrinks the history a node sends to the LLM: the
latest tool result keeps its full text; earlier tool results longer than
``GUARDRAILS_COMPACT_THRESHOLD_CHARS`` (default 2000) are replaced with a digest
``<digest: first 400 chars ... [N chars omitted] ... last 400 chars>``. The
original messages (and thus state/checkpoints) are never mutated.
"""

import pytest
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage

from tradingagents.guardrails.context import compact_for_send

ROUNDS = 15
RESULT_CHARS = 3000
DIGEST_MARKER = "<digest:"


def _history(*, rounds=ROUNDS, size=RESULT_CHARS):
    """Alternating tool-call / tool-result messages, ``rounds`` of each."""
    messages = []
    for index in range(rounds):
        messages.append(
            AIMessage(
                content="",
                tool_calls=[{"name": f"get_{index}", "args": {}, "id": f"call-{index}"}],
            )
        )
        body = f"round-{index}-" + ("x" * size)
        messages.append(
            ToolMessage(content=body, tool_call_id=f"call-{index}", name=f"get_{index}")
        )
    return messages


def _tool_contents(messages):
    return [m.content for m in messages if isinstance(m, ToolMessage)]


@pytest.mark.unit
def test_compaction_reduces_sent_chars_by_at_least_half(monkeypatch):
    """REQ-COST-001: sent characters drop by >= 50% on 15 rounds of 3000 chars."""
    monkeypatch.setenv("GUARDRAILS_COMPACT", "true")
    messages = _history()

    compacted = compact_for_send(messages)

    original_chars = sum(len(m.content) for m in messages if isinstance(m, ToolMessage))
    sent_chars = sum(len(m.content) for m in compacted if isinstance(m, ToolMessage))
    assert sent_chars <= 0.5 * original_chars


@pytest.mark.unit
def test_latest_tool_result_kept_full(monkeypatch):
    """REQ-COST-001: the most recent tool result keeps its entire text."""
    monkeypatch.setenv("GUARDRAILS_COMPACT", "true")
    messages = _history()

    compacted = compact_for_send(messages)

    original_last = _tool_contents(messages)[-1]
    compacted_last = _tool_contents(compacted)[-1]
    assert compacted_last == original_last


@pytest.mark.unit
def test_older_results_carry_digest_marker(monkeypatch):
    """REQ-COST-001: older over-threshold results are replaced with the digest marker."""
    monkeypatch.setenv("GUARDRAILS_COMPACT", "true")
    messages = _history()

    compacted = compact_for_send(messages)
    older = _tool_contents(compacted)[:-1]

    assert older, "expected older results to be present"
    assert all(DIGEST_MARKER in content for content in older)


@pytest.mark.unit
def test_original_messages_unchanged(monkeypatch):
    """REQ-COST-001: state/checkpoint keep full text; originals are not mutated."""
    monkeypatch.setenv("GUARDRAILS_COMPACT", "true")
    messages = _history()
    before = [m.content for m in messages if isinstance(m, ToolMessage)]

    compact_for_send(messages)

    after = [m.content for m in messages if isinstance(m, ToolMessage)]
    assert after == before
    assert all(DIGEST_MARKER not in content for content in after)


@pytest.mark.unit
def test_disabled_returns_unchanged_content(monkeypatch):
    """REQ-COST-001: GUARDRAILS_COMPACT=false disables compaction completely."""
    monkeypatch.setenv("GUARDRAILS_COMPACT", "false")
    messages = _history()

    compacted = compact_for_send(messages)

    assert _tool_contents(compacted) == _tool_contents(messages)
    assert all(DIGEST_MARKER not in content for content in _tool_contents(compacted))


@pytest.mark.unit
def test_wrap_up_turn_sends_compacted_history(monkeypatch):
    """REQ-COST-001: the wrap-up turn (after tool rounds) also sends compacted history."""
    from langchain_core.prompts import ChatPromptTemplate, MessagesPlaceholder
    from langchain_core.runnables import RunnableLambda

    from tradingagents.agents.analysts.turn import WRAP_UP, take_turn

    monkeypatch.setenv("GUARDRAILS_COMPACT", "true")

    messages = _history()
    messages.append(HumanMessage(content=WRAP_UP))
    latest_tool_text = _tool_contents(messages)[-1]

    captured = {}

    def capture(prompt_value):
        text = prompt_value.to_string() if hasattr(prompt_value, "to_string") else str(prompt_value)
        captured["text"] = text
        return AIMessage(content="report")

    prompt = ChatPromptTemplate.from_messages(
        [
            ("system", "analyst prompt; tools: {tool_names}"),
            MessagesPlaceholder(variable_name="messages"),
        ]
    ).partial(tool_names="none")

    llm = RunnableLambda(capture)
    result, report = take_turn(prompt, llm, (), messages)

    assert report == "report"
    assert "<digest:" in captured["text"]
    assert latest_tool_text in captured["text"]
