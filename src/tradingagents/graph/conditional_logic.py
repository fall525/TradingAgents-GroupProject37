from tradingagents.agents.state import AgentState
from tradingagents.dataflows.config import get_config


class ConditionalLogic:
    """Handles conditional logic for determining graph flow."""

    def __init__(self, max_debate_rounds=1, max_risk_discuss_rounds=1):
        """Initialize with configuration parameters."""
        self.max_debate_rounds = max_debate_rounds
        self.max_risk_discuss_rounds = max_risk_discuss_rounds

    def should_continue_debate(self, state: AgentState) -> str:
        """Determine if debate should continue.

        In enhanced research mode (``research_enabled`` with a ``research_state``
        snapshot) both openings run first, then at least one complete Bull-and-
        Bear cross round, up to the configured ``research_max_cross_rounds`` cap.
        A round counts only after both its turns commit; at the cap the route
        goes to the existing Research Manager. Without enhanced research the
        legacy ``2 * max_debate_rounds`` turn budget applies unchanged.
        """
        research_state = state.get("research_state")
        if get_config().get("research_enabled", False) and isinstance(research_state, dict):
            max_cross = research_state.get("max_cross_rounds")
            if not isinstance(max_cross, int) or max_cross <= 0:
                max_cross = self._max_cross_rounds()
            count = state["investment_debate_state"]["count"]
            completed = 0 if count < 2 else (count - 2) // 2
            if completed >= max_cross:
                return "Research Manager"
            expected = research_state.get("expected_actor")
            if expected == "bull":
                return "Bull Researcher"
            if expected == "bear":
                return "Bear Researcher"
            # Fall through to the committed-speaker flip below when the snapshot
            # carries no expected actor.

        if (
            state["investment_debate_state"]["count"] >= 2 * self.max_debate_rounds
        ):  # max_debate_rounds turns each for bull and bear
            return "Research Manager"
        if state["investment_debate_state"]["current_response"].startswith("Bull"):
            return "Bear Researcher"
        return "Bull Researcher"

    @staticmethod
    def _max_cross_rounds() -> int:
        """Read and validate the cross-round cap from the run configuration."""
        from tradingagents.agents.research_support.research_state import (
            research_max_cross_rounds,
        )

        return research_max_cross_rounds()

    def should_continue_risk_analysis(self, state: AgentState) -> str:
        """Determine if risk analysis should continue."""
        if (
            state["risk_debate_state"]["count"] >= 3 * self.max_risk_discuss_rounds
        ):  # max_risk_discuss_rounds turns each for the three risk analysts
            return "Portfolio Manager"
        if state["risk_debate_state"]["latest_speaker"].startswith("Aggressive"):
            return "Conservative Analyst"
        if state["risk_debate_state"]["latest_speaker"].startswith("Conservative"):
            return "Neutral Analyst"
        return "Aggressive Analyst"
