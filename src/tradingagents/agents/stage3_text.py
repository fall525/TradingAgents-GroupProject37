"""Read visible model text without turning content-block metadata into prose."""

from __future__ import annotations

from typing import Any

from tradingagents.agents.stage3_guard import Stage3ContractError
from tradingagents.message_content import extract_visible_text


def visible_text(content: Any, *, actor: str, code: str) -> str:
    """Accept plain text or supported text blocks, then require nonblank text.

    Concatenation follows the message text accessor's fragment semantics.
    Reasoning and tool blocks are not a visible response. Their dictionaries
    must never become an analyst argument through string conversion.
    """
    text = extract_visible_text(content)
    if not text.strip():
        raise Stage3ContractError(code, actor)
    return text
