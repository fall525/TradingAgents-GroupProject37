"""Deterministic Stage 3 receiving examples with simulated evidence and no services."""

import argparse
import json

from langchain_core.messages import AIMessage

from tradingagents.agents import (
    create_aggressive_debator,
    create_conservative_debator,
    create_neutral_debator,
    create_trader,
)
from tradingagents.agents.schemas import TraderProposal
from tradingagents.agents.stage3_guard import RISK_TEXT_FIELDS, ROLES, Stage3Guard
from tradingagents.agents.stage3_portfolio import read_stage3_portfolio_handoff
from tradingagents.agents.stage3_quality import REPORT_KEYS
from tradingagents.agents.stage3_voting import RiskBallot, Stage3Voting
from tradingagents.guardrails.envelope import AnalystReportEnvelope


class ExampleModel:
    """Return fixed demonstration judgments without an API client."""

    def __init__(self, action):
        self.action = action

    def with_structured_output(self, schema):
        action = self.action

        class Bound:
            def invoke(self, value):
                if schema is TraderProposal:
                    return schema(action="Buy", reasoning="Simulated research supports entry")
                if schema is RiskBallot:
                    return schema(action=action, reasoning="Simulated market and news evidence",
                                  evidence_fields=["market_report", "news_report"])
                raise AssertionError("Unexpected demonstration schema")

        return Bound()

    def invoke(self, value):
        return AIMessage(content="Consider the opportunity, uncertainty and loss limits")


def example(case):
    """Call actual factories, guards, ballots and reader on fixed simulated inputs."""
    state = {
        "company_of_interest": "SYMBOL", "trade_date": "analysis-boundary",
        "investment_plan": "Research recommendation with stated evidence limitations",
        "risk_debate_state": {**dict.fromkeys(RISK_TEXT_FIELDS, ""), "count": 0},
        "messages": [],
    }
    for analyst, field in REPORT_KEYS.items():
        state[field] = f"Simulated {analyst} report"
    state["analyst_quality"] = {
        analyst: AnalystReportEnvelope(
            analyst=analyst, symbol=state["company_of_interest"],
            trade_date=state["trade_date"], status="ok", report_md=state[field],
            generated_at="example-observation-boundary",
        ).to_dict()
        for analyst, field in REPORT_KEYS.items()
    }
    if case == "disabled":
        state["analyst_quality"]["news"]["status"] = "partial"
    model = ExampleModel("Sell" if case == "review" else "Buy")
    guard = Stage3Guard(1)
    state.update(guard.wrap_trader(create_trader(model))(state))
    factories = (create_aggressive_debator, create_conservative_debator, create_neutral_debator)
    for role, factory in zip(ROLES, factories, strict=True):
        state.update(guard.wrap_risk(factory(model), role)(state))
    enabled = case != "disabled"
    if enabled:
        voting = Stage3Voting(guard, model)
        for role in ROLES:
            state.update(voting.node(role)(state))
        state.update(voting.finalize(state))
        state.update(voting.handoff(state))
    else:
        state.update(guard.handoff(state))
    return read_stage3_portfolio_handoff(state, round_limit=1, voting_enabled=enabled)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case", choices=["normal", "review", "disabled"], default="normal")
    args = parser.parse_args()
    print(json.dumps(example(args.case), ensure_ascii=False, indent=2))
