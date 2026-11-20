"""Extract visible message text without exposing reasoning or tool blocks."""

from __future__ import annotations

from collections.abc import Mapping
from copy import copy
from typing import Any


def extract_visible_text(content: Any) -> str:
    """Keep plain strings and concatenate supported visible content fragments.

    Missing or malformed visible text becomes empty text. The receiving stage
    remains responsible for its existing empty-response policy.
    """
    if isinstance(content, str):
        return content
    if not isinstance(content, list):
        return ""
    pieces = []
    for block in content:
        if isinstance(block, str):
            pieces.append(block)
        elif isinstance(block, Mapping):
            if block.get("type") in ("text", "output_text"):
                text = block.get("text")
                if not isinstance(text, str):
                    return ""
                pieces.append(text)
        else:
            return ""
    text = "".join(pieces)
    return text if text.strip() else ""


def copy_visible_message(message: Any) -> Any:
    """Normalize content without mutating the source or dropping other fields."""
    content = message.content
    if isinstance(content, str):
        return message
    text = extract_visible_text(content)
    model_copy = getattr(message, "model_copy", None)
    if callable(model_copy):
        return model_copy(update={"content": text})
    normalized = copy(message)
    if normalized is message:
        raise TypeError("The response cannot be copied without changing its source")
    normalized.content = text
    return normalized
