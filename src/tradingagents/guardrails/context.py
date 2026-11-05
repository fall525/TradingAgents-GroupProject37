"""Send-time context compaction X-1 (REQ-COST-001).

The latest tool result is what the next turn reasons about, so it keeps its full
text. Earlier tool results larger than the threshold are replaced with a digest
that keeps the head and tail. The messages in ``state`` (and checkpoint) are
never mutated: a new list of messages is returned.
"""

from tradingagents.guardrails import config

_HEAD = 400
_TAIL = 400


def _digest(content: str, threshold: int) -> str:
    if len(content) <= threshold:
        return content
    omitted = len(content) - _HEAD - _TAIL
    return f"<digest: {content[:_HEAD]} ... [{omitted} chars omitted] ... {content[-_TAIL:]}>"


def _is_tool_message(message) -> bool:
    return getattr(message, "tool_call_id", None) is not None


def _with_content(message, content: str):
    """A copy of ``message`` with a new content field (never mutating the original)."""
    if content == getattr(message, "content", None):
        return message
    copy = getattr(message, "model_copy", None)
    if callable(copy):
        return copy(update={"content": content})
    clone = getattr(message, "copy", None)
    if callable(clone):
        return clone(update={"content": content})
    return message


def compact_for_send(messages):
    """Return a send-time view of ``messages`` with older tool results digested (REQ-COST-001)."""
    original = list(messages)
    if not config.compact_enabled():
        return original

    latest_index = None
    for index, message in enumerate(original):
        if _is_tool_message(message):
            latest_index = index

    threshold = config.compact_threshold_chars()
    compacted = []
    for index, message in enumerate(original):
        if index == latest_index or not _is_tool_message(message):
            compacted.append(message)
            continue
        content = getattr(message, "content", "")
        if not isinstance(content, str):
            compacted.append(message)
            continue
        compacted.append(_with_content(message, _digest(content, threshold)))
    return compacted
