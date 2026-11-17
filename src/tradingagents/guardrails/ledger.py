"""Ledger outcome classification for analyst data fetches (REQ-FR-001, D-1).

Every data fetch an analyst makes is recorded as a structured entry whose
outcome is one of six classes: ``no_data_sentinel``, ``unavailable_sentinel``,
``unavailable_placeholder``, ``error``, ``empty`` or ``ok``. The classes mirror
the sentinel strings the data router and sentiment vendors already emit, so a
failure stays traceable instead of being silently folded into "no data".
"""

import threading


def classify(text: str) -> str:
    """Classify one tool result (REQ-FR-001).

    Precedence is fixed so a sentinel is never mistaken for a later class: the
    router's ``NO_DATA_AVAILABLE:`` / ``DATA_UNAVAILABLE:`` prefixes come first,
    then sentiment placeholders, then the LangGraph ToolNode ``Error:`` template,
    then emptiness, and finally ``ok``.
    """
    if text.startswith("NO_DATA_AVAILABLE:"):
        return "no_data_sentinel"
    if text.startswith("DATA_UNAVAILABLE:"):
        return "unavailable_sentinel"
    if "<stocktwits unavailable:" in text or "<Reddit unavailable:" in text:
        return "unavailable_placeholder"
    if text.startswith("Error:"):
        return "error"
    if text.strip() == "":
        return "empty"
    return "ok"


def _vendor_chain_for(tool: str) -> list[str]:
    """Best-effort vendor chain for a tool name from the dataflows router (fail-open)."""
    try:
        from tradingagents.dataflows import router

        category = router.get_category_for_method(tool)
        configured = router.get_vendor(category, tool)
        return [v.strip() for v in str(configured).split(",") if v.strip()]
    except Exception:  # noqa: BLE001 - routing info is optional provenance
        return []


def build_ledger(messages) -> list[dict]:
    """Parse a message history into ledger entries (REQ-FR-001, REQ-FR-009).

    Each ``AIMessage`` tool call is paired with the ``ToolMessage`` carrying the
    same ``tool_call_id``; the paired result is classified via :func:`classify`.
    Duck-typed on ``tool_calls`` / ``tool_call_id`` so it does not import the
    message classes. Entries are deduped by ``(tool, call id)``.
    """
    results: dict[str, str] = {}
    for message in messages or ():
        call_id = getattr(message, "tool_call_id", None)
        if call_id is not None and hasattr(message, "content"):
            content = message.content
            results[call_id] = content if isinstance(content, str) else str(content)

    ledger: list[dict] = []
    seen: set[tuple[str, str]] = set()
    for message in messages or ():
        for call in getattr(message, "tool_calls", None) or ():
            name = str(call.get("name", ""))
            call_id = str(call.get("id", ""))
            key = (name, call_id)
            if key in seen:
                continue
            seen.add(key)
            args = call.get("args") or {}
            text = results.get(call.get("id"), "")
            ledger.append(
                {
                    "tool": name,
                    "args": args if isinstance(args, dict) else {"_raw": args},
                    "outcome": classify(text),
                    "detail": text[:500],
                    "vendor_chain": _vendor_chain_for(name),
                }
            )
    return ledger


# ---------------------------------------------------------------------------
# Prefetch staging (REQ-FR-001): analysts that fetch data before the model call
# (sentiment) have no tool rounds to parse, so they record their sources here.
# Thread-local so parallel analysts never see each other's staging.
# ---------------------------------------------------------------------------

_prefetch = threading.local()


def _prefetch_store() -> dict:
    store = getattr(_prefetch, "records", None)
    if store is None:
        store = {}
        _prefetch.records = store
    return store


def record_prefetch(analyst: str, source: str, block: str, *, window=()) -> None:
    """Record one pre-fetched source for ``analyst`` (REQ-FR-001)."""
    text = block if isinstance(block, str) else str(block)
    args = {"window": list(window)} if window else {}
    store = _prefetch_store()
    store.setdefault(analyst, []).append(
        {
            "tool": source,
            "args": args,
            "outcome": classify(text),
            "detail": text[:500],
            "vendor_chain": [],
        }
    )


def consume_prefetch(analyst: str) -> list[dict]:
    """Drain and return the staged records for ``analyst`` (REQ-FR-001)."""
    store = _prefetch_store()
    return store.pop(analyst, [])


def reset() -> None:
    """Clear all staged prefetch records (for tests and run isolation)."""
    _prefetch.records = {}
