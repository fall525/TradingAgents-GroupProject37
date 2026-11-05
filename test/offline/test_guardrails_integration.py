"""Wiring for analyst_quality: state reducer (REQ-INV-006) and subgraph export (ARCH-EA-001).

REQ-INV-006: ``AgentState.analyst_quality`` declares the ``_merge_analyst_quality``
reducer (``{**left, **right}``, None-safe), so parallel analyst writes never lose
keys; the subgraph output whitelist must also carry the key.

ARCH-EA-001: the wiring is purely additive in ``agents/state.py`` and
``graph/setup.py``.
"""

import pytest
from langchain_core.messages import AIMessage
from langgraph.graph import END, START, StateGraph

from tradingagents.agents.state import AgentState, _merge_analyst_quality
from tradingagents.graph.analyst_execution import AnalystNodeSpec
from tradingagents.graph.setup import _analyst_graph


@pytest.mark.unit
def test_agent_state_has_analyst_quality_reducer():
    """REQ-INV-006: the analyst_quality channel declares a merge reducer."""
    annotations = AgentState.__annotations__
    assert "analyst_quality" in annotations
    metadata = getattr(annotations["analyst_quality"], "__metadata__", ())
    assert _merge_analyst_quality in metadata


@pytest.mark.unit
@pytest.mark.parametrize(
    ("left", "right"),
    [
        (None, None),
        (None, {"market": 1}),
        ({"market": 1}, None),
        ({"market": 1}, {"sentiment": 2}),
    ],
)
def test_merge_analyst_quality_merges_and_tolerates_none(left, right):
    """REQ-INV-006: the reducer merges both sides and treats None as empty."""
    merged = _merge_analyst_quality(left, right)
    expected = {**(left or {}), **(right or {})}
    assert merged == expected


@pytest.mark.unit
def test_state_graph_keeps_parallel_analyst_keys():
    """REQ-INV-006: two nodes writing different analyst keys in a graph merge both."""

    def market(state):
        return {"analyst_quality": {"market": {"status": "ok"}}}

    def sentiment(state):
        return {"analyst_quality": {"sentiment": {"status": "partial"}}}

    graph = StateGraph(AgentState)
    graph.add_node("market", market)
    graph.add_node("sentiment", sentiment)
    graph.add_edge(START, "market")
    graph.add_edge("market", "sentiment")
    graph.add_edge("sentiment", END)
    compiled = graph.compile()

    result = compiled.invoke({"messages": [AIMessage(content="start")]})
    assert set(result["analyst_quality"]) == {"market", "sentiment"}


@pytest.mark.unit
def test_analyst_graph_exports_analyst_quality():
    """ARCH-EA-001: the analyst subgraph's output whitelist bubbles analyst_quality."""

    def agent(state):
        return {
            "messages": [AIMessage(content="report")],
            "market_report": "the report",
            "analyst_quality": {"market": {"status": "ok"}},
        }

    spec = AnalystNodeSpec(
        key="market",
        agent_node="Market Analyst",
        report_key="market_report",
        tools=(),
    )
    compiled = _analyst_graph(spec, agent, max_tool_rounds=1)

    result = compiled.invoke({"messages": [AIMessage(content="start")]})
    assert result["market_report"] == "the report"
    assert result["analyst_quality"] == {"market": {"status": "ok"}}
