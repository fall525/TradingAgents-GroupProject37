"""Ledger outcome classification for analyst data fetches (REQ-FR-001, D-1).

Every data fetch an analyst makes is recorded as a structured entry whose
outcome is one of six classes: ``no_data_sentinel``, ``unavailable_sentinel``,
``unavailable_placeholder``, ``error``, ``empty`` or ``ok``. The classes mirror
the sentinel strings the data router and sentiment vendors already emit, so a
failure stays traceable instead of being silently folded into "no data".
"""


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
