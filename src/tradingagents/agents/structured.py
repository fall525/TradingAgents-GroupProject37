"""Structured compatibility fallback; runtime failures propagate unchanged."""

from __future__ import annotations

import logging
from collections.abc import Callable
from typing import Any, TypeVar

from pydantic import BaseModel

from tradingagents.message_content import extract_visible_text
from tradingagents.reliability import ErrorCategory, classify_error, record_fallback

logger = logging.getLogger(__name__)

T = TypeVar("T", bound=BaseModel)

# Schema-only structured output binds exactly one tool (the schema itself), so a
# model that reaches for a search tool emits an unknown tool call and the whole
# structured attempt is discarded for a free-text retry. Agents on this path
# state the constraint explicitly rather than relying on the binding alone
# (#1130).
NO_EXTERNAL_TOOLS = (
    "Use only the evidence provided in this prompt. Do not call external tools "
    "or search the web; if something is missing, say so explicitly."
)


def bind_structured(llm: Any, schema: type[T], agent_name: str) -> Any | None:
    """Bind the schema; only explicitly unsupported capability returns None."""
    # An absent method is unsupported, but AttributeError *inside* binding is a
    # real implementation failure and must propagate.
    binder = getattr(llm, "with_structured_output", None)
    if binder is None:
        return None
    try:
        return binder(schema)
    except NotImplementedError:
        logger.warning("%s: structured output unsupported; using free text", agent_name)
        return None


def invoke_structured(structured_llm: Any | None, prompt: Any, agent_name: str) -> T | None:
    """Return a structured result or a known parse miss; propagate runtime errors."""
    if structured_llm is None:
        return None
    try:
        return structured_llm.invoke(prompt)
    except Exception as exc:
        failure = classify_error(exc, component=agent_name, operation="invoke_structured")
        if failure.category != ErrorCategory.SCHEMA_PARSE:
            raise
        logger.warning("%s: %s", agent_name, failure.safe_message)
        return None


def invoke_structured_or_freetext(
    structured_llm: Any | None,
    plain_llm: Any,
    prompt: Any,
    render: Callable[[T], str],
    agent_name: str,
) -> str:
    """Render structured output or switch once for an eligible compatibility miss."""
    result = invoke_structured(structured_llm, prompt, agent_name)
    if result is not None:
        return render(result)
    record_fallback(
        component=agent_name,
        operation="invoke_structured_or_freetext",
        from_target="structured",
        to_target="free_text",
        reason_category=(ErrorCategory.STRUCTURED_UNSUPPORTED
                         if structured_llm is None else ErrorCategory.SCHEMA_PARSE),
        guarantee_degraded=True,
    )
    return extract_visible_text(plain_llm.invoke(prompt).content)
