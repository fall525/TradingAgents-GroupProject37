"""End-to-end: a full offline run exposes four quality envelopes (REQ-FR-006, REQ-FR-008).

Reuses the scripted model and offline vendor fixture from the existing end-to-end
test so the run needs no network or API key.
"""

import pytest

from test.offline.test_graph_end_to_end import (  # noqa: F401
    TRADE_DATE,
    ScriptedModel,
    _graph,
    offline,
)

REPORT_KEYS = {
    "market": "market_report",
    "sentiment": "sentiment_report",
    "news": "news_report",
    "fundamentals": "fundamentals_report",
}


@pytest.mark.unit
def test_full_run_exposes_four_quality_envelopes(tmp_path, monkeypatch, offline):  # noqa: F811
    """REQ-FR-006/FR-008: the run yields all four envelopes and writes four JSON files."""
    persist = tmp_path / "quality"
    monkeypatch.setenv("GUARDRAILS_PERSIST_DIR", str(persist))
    monkeypatch.setenv("GUARDRAILS_PERSIST", "true")
    monkeypatch.setenv("GUARDRAILS_ENABLED", "true")

    graph = _graph(tmp_path, monkeypatch, ScriptedModel())
    state, _signal = graph.propagate("NVDA", TRADE_DATE)

    quality = state["analyst_quality"]
    assert set(quality) == {"market", "sentiment", "news", "fundamentals"}

    for analyst, report_key in REPORT_KEYS.items():
        assert quality[analyst]["report_md"] == state[report_key]

    files = list(persist.rglob("*.quality.json"))
    assert len(files) == 4, sorted(str(path) for path in files)
