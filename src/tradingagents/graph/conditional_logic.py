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
            # Below the cap, enhanced research always runs another turn: derive
            # the speaker from the committed turn count when a legacy snapshot
            # lacks ``expected_actor``. The legacy total-turn limit is confined to
            # the legacy path below and must not end an enhanced debate early.
            expected = research_state.get("expected_actor")
            if expected not in ("bull", "bear"):
                expected = self._next_expected_actor(count)
            return "Bull Researcher" if expected == "bull" else "Bear Researcher"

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

    @staticmethod
    def _next_expected_actor(count: int) -> str:
        """The next speaker derived from the committed turn count."""
        from tradingagents.agents.research_support.research_state import (
            next_expected_actor,
        )

        return next_expected_actor(count)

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
