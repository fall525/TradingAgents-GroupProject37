"""Replay all five stages through real graph, CLI, approval and audit code.

Only external model responses, identity lookup and prefetched vendor responses
are fixed here. The graph, four analysts, research, trading, risk, portfolio
approval and audit implementations are the production modules.
"""

import json
from collections import Counter
from copy import deepcopy
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace

import pytest
from langchain_core.messages import AIMessage
from langchain_core.runnables import Runnable, RunnableLambda

from cli.audit import AuditSession
from cli.models import AnalystType
from cli.run import _execute_analysis
from cli.stats_handler import StatsCallbackHandler
from tradingagents.agents.analysts import sentiment_analyst
from tradingagents.agents.research_support.claims import _ClaimsEnvelope
from tradingagents.agents.schemas import (
    PortfolioDecision,
    ResearchPlan,
    SentimentReport,
    TraderProposal,
    render_research_plan,
)
from tradingagents.agents.stage3_approval import PortfolioReviewResolution
from tradingagents.agents.stage3_voting import RiskBallot
from tradingagents.default_config import DEFAULT_CONFIG
from tradingagents.graph import trading_graph
from tradingagents.portfolio_review import (
    AccountSnapshot,
    ApprovalLimits,
    BaselineRule,
    DecisionStatus,
)

REPORTS = {
    "market": "market_report", "sentiment": "sentiment_report",
    "news": "news_report", "fundamentals": "fundamentals_report",
}
ANALYSIS_DATE = "2024-01-02"


def prompt_text(value):
    if isinstance(value, list):
        return "\n".join(item["content"] if isinstance(item, dict) else str(item.content)
                         for item in value)
    return str(value)


class ReplayModel(Runnable):
    """Fixed provider replies, without an SDK client or market-data claims."""

    def __init__(self, pm_fallback):
        self.pm_fallback = pm_fallback
        self.calls = Counter()
        self.trader_inputs = []
        self.plan = ResearchPlan(recommendation="Buy", rationale="Synthetic research replay.",
                                 strategic_actions="Preserve the stated evidence limitations.")

    def bind_tools(self, tools, **kwargs):
        return self

    def with_structured_output(self, schema):
        if schema is PortfolioDecision and self.pm_fallback:
            raise NotImplementedError("Replay provider selects the text path")

        def reply(value):
            self.calls[schema.__name__] += 1
            if schema is _ClaimsEnvelope:
                # Unavailable replay evidence supports no opening factual claim.
                return schema(claims=[])
            if schema is SentimentReport:
                return schema(overall_band="Neutral", overall_score=5, confidence="low",
                              narrative="Replay sources are unavailable. No market sentiment is asserted.")
            if schema is ResearchPlan:
                return self.plan
            if schema is TraderProposal:
                self.trader_inputs.append(prompt_text(value))
                return schema(action="Buy", reasoning="Synthetic proposal replay.")
            if schema is PortfolioDecision:
                return schema(rating="Buy", executive_summary="Synthetic advisory replay.",
                              investment_thesis="Business review must resolve the evidence limits.")
            if schema is RiskBallot:
                return schema(action="Hold", reasoning="No verified directional evidence in this replay.",
                              evidence_fields=[])
            raise AssertionError(f"Unexpected replay schema: {schema.__name__}")

        return RunnableLambda(reply)

    def invoke(self, value, config=None, **kwargs):
        if isinstance(value, str) and "As the Portfolio Manager" in value:
            self.calls["portfolio_text"] += 1
            return AIMessage(content="**Rating**: Buy\n\nSynthetic advisory replay. Review remains required.")
        self.calls["report_or_discussion"] += 1
        return AIMessage(content="Synthetic report or discussion. No external market facts are asserted.")


@pytest.mark.parametrize("mode", ["invoke", "cli_stream"])
@pytest.mark.parametrize("voting", [False, True], ids=["voting_disabled", "voting_enabled"])
@pytest.mark.parametrize("pm_fallback", [False, True], ids=["structured_pm", "text_pm"])
def test_real_pipeline_retains_evidence_and_requires_bound_approval(
    tmp_path, monkeypatch, capsys, mode, voting, pm_fallback,
):
    directory = tmp_path.resolve()
    monkeypatch.setenv("GUARDRAILS_ENABLED", "true")
    monkeypatch.setenv("GUARDRAILS_PERSIST", "true")
    monkeypatch.setenv("GUARDRAILS_PERSIST_DIR", str(directory / "quality"))
    model = ReplayModel(pm_fallback)
    monkeypatch.setattr(trading_graph, "create_tier_client",
                        lambda *args, **kwargs: SimpleNamespace(get_llm=lambda: model))
    monkeypatch.setattr(trading_graph, "resolve_instrument_identity",
                        lambda *args, **kwargs: {"company_name": "Replay Corporation", "currency": "USD"})
    monkeypatch.setattr(sentiment_analyst, "fetch_stocktwits_messages",
                        lambda *args, **kwargs: "<stocktwits unavailable: offline replay>")
    monkeypatch.setattr(sentiment_analyst, "fetch_reddit_posts",
                        lambda *args, **kwargs: "<Reddit unavailable: offline replay>")
    monkeypatch.setattr(sentiment_analyst.get_news, "func",
                        lambda *args, **kwargs: "DATA_UNAVAILABLE: offline replay")

    config = deepcopy(DEFAULT_CONFIG)
    config.update(results_dir=str(directory / "results"), data_cache_dir=str(directory / "cache"),
                  memory_log_path=str(directory / "memory.md"), checkpoint_enabled=False,
                  stage3_voting_enabled=voting, research_enabled=True,
                  max_debate_rounds=1, max_risk_discuss_rounds=1,
                  research_max_cross_rounds=1, app_retry_max_attempts=0)
    ticker = "PIPE"
    stats = StatsCallbackHandler()
    run_dir = Path(config["results_dir"]) / ticker / ANALYSIS_DATE / "runs" / "replay"
    audit = AuditSession.begin(
        run_dir=run_dir, descriptor={"run_id": "replay", "ticker": ticker,
                                    "trade_date": ANALYSIS_DATE,
                                    "analysts": [analyst.value for analyst in AnalystType]},
        config=config, stats_handler=stats,
    )
    error = None
    try:
        if mode == "invoke":
            graph = trading_graph.TradingAgentsGraph(config=config, callbacks=[stats])
            state, _ = graph.propagate(ticker, ANALYSIS_DATE)
        else:
            state, graph, _ = _execute_analysis(
                {"ticker": ticker, "analysis_date": ANALYSIS_DATE, "asset_type": "stock",
                 "analysts": list(AnalystType)}, config, stats, None,
            )

        quality = deepcopy(state["analyst_quality"])
        assert set(quality) == set(REPORTS)
        for analyst, field in REPORTS.items():
            assert state[field].strip()
            assert quality[analyst]["report_md"] == state[field]
        assert len(list((directory / "quality").rglob("*.quality.json"))) == 4
        assert state["investment_plan"] == render_research_plan(model.plan)
        assert model.calls["ResearchPlan"] == 1
        research_state = deepcopy(state["research_state"])
        assert research_state["schema_version"] == "1"
        assert research_state["openings"] == [
            {"analyst": "bull", "phase": "opening"},
            {"analyst": "bear", "phase": "opening"},
        ]
        claim_records = research_state["claim_records"]
        assert [record["analyst"] for record in claim_records] == ["bull", "bear", "bull", "bear"]
        assert model.calls["_ClaimsEnvelope"] == 4
        for record in claim_records:
            assert record["mode"] == "structured"
            assert json.loads(record["original_reply"]) == {"claims": []}
            assert all(record[bucket] == [] for bucket in (
                "accepted", "discussion", "unresolved", "rejected",
            ))
        assert model.trader_inputs and state["investment_plan"] in model.trader_inputs[0]
        assert state["stage3_control"]["status"] == "READY"
        assert state["risk_debate_state"]["latest_speaker"] == "Judge"
        assert (state.get("stage3_vote") or {}).get("status") == ("FINALIZED" if voting else None)

        receipt = graph.read_stage3_handoff(state)
        assert receipt["stage3_status"] == "READY"
        assert receipt["voting_enabled"] is voting
        assert receipt["requires_portfolio_review"]
        assert receipt["quantity_owner"] == "stage4"
        assert receipt["original_quantity_available"] is False
        assert receipt["execution_authorized"] is False
        log = Path(config["results_dir"]) / ticker / "TradingAgentsStrategy_logs" / f"full_states_log_{ANALYSIS_DATE}.json"
        saved_state = json.loads(log.read_text())
        assert graph.read_stage3_handoff(saved_state) == receipt
        assert saved_state["analyst_quality"] == quality

        snapshot = AccountSnapshot.from_values(
            symbol=ticker, currency="USD", cash="1000", shares=10, price="10",
            price_at=ANALYSIS_DATE, account_source="replay-account", price_source="replay-quote",
            input_mode="historical", snapshot_id="replay-snapshot", account_version=0,
        )
        rule = BaselineRule.from_values(alpha_buy="0.2", alpha_sell="0.5", version="replay-v1")
        limits = ApprovalLimits.from_values(transaction_amount="100")
        before = deepcopy(state)
        pending = graph.approve_result(state, snapshot=snapshot, rule=rule, limits=limits)
        assert pending.approval.status is DecisionStatus.REVIEW_REQUIRED
        assert pending.approval.approved_quantity is None and pending.approval.account_after is None

        resolution = PortfolioReviewResolution(
            status="CLEARED", binding=graph.stage3_review_binding(state, snapshot=snapshot,
                                                                  rule=rule, limits=limits),
            reviewer="replay-review-process", reason="Explicit acceptance of synthetic replay inputs",
        )
        approved = graph.approve_result(state, snapshot=snapshot, rule=rule,
                                        limits=limits, review=resolution)
        assert approved.approval.status is DecisionStatus.APPROVED
        assert approved.approval.action == "BUY"
        assert approved.approval.approved_quantity == 10
        json.dumps(approved.to_dict(), allow_nan=False)

        stale = graph.approve_result(state, snapshot=replace(snapshot, account_version=1),
                                     rule=rule, limits=limits, review=resolution)
        assert stale.approval.status is DecisionStatus.REVIEW_REQUIRED
        wrong = graph.approve_result(state, snapshot=replace(snapshot, symbol="OTHER"),
                                     rule=rule, limits=limits, review=resolution)
        missing = graph.approve_result(state)
        for result in (stale, wrong, missing):
            assert result.approval.approved_quantity is None
            assert result.approval.account_after is None
        assert wrong.approval.status is missing.approval.status is DecisionStatus.BLOCKED
        assert state == before
        assert state["analyst_quality"] == quality
        assert state["research_state"] == research_state

        facts = audit.finish(status="success", final_state=state)
        assert facts["portfolio_approval"] == {
            "attempts": 5, "counts": {"approved": 1, "review_required": 2, "blocked": 2},
            "last_status": "blocked",
        }
        pm_fallbacks = [event for event in facts["reliability"]["fallbacks"]
                        if event["component"] == "Portfolio Manager"]
        assert sum(event["count"] for event in pm_fallbacks) == int(pm_fallback)
        assert model.calls["portfolio_text"] == int(pm_fallback)
        assert model.calls["PortfolioDecision"] == int(not pm_fallback)
        if pm_fallbacks:
            assert len(pm_fallbacks) == 1
            assert pm_fallbacks[0]["reason_category"] == "structured_unsupported"
        stored_audit = json.loads((run_dir / "audit/run_audit.json").read_text())
        assert stored_audit == facts
        assert facts["run"]["status"] == "success"
        assert facts["result"]["final_rating"] == "Buy"
    except BaseException as exc:
        error = exc
        raise
    finally:
        if not audit._finished:
            audit.finish(status="failed", error=error)
        capsys.readouterr()
