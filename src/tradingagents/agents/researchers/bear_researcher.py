from tradingagents.agents.context import (
    get_instrument_context_from_state,
    get_language_instruction,
    opponent_argument_or_opening,
    report_or_absent,
)
from tradingagents.agents.research_support.quality import (
    evaluate_analyst_quality,
    render_report_material,
)
from tradingagents.dataflows.config import get_config
from tradingagents.guardrails import render_quality_summary
from tradingagents.message_content import extract_visible_text


def _report_material(state) -> dict:
    """Per-analyst report strings, filtered through the shared quality evaluator.

    Enhanced mode only. Reads ``analyst_quality`` read-only; a report-level
    error, a missing/empty report, or absent quality metadata is not supplied
    as directional evidence.
    """
    results = evaluate_analyst_quality(
        state.get("analyst_quality"),
        {
            "market_report": state.get("market_report", ""),
            "sentiment_report": state.get("sentiment_report", ""),
            "news_report": state.get("news_report", ""),
            "fundamentals_report": state.get("fundamentals_report", ""),
        },
    )
    return render_report_material(results)


def create_bear_researcher(llm):
    def bear_node(state) -> dict:
        investment_debate_state = state["investment_debate_state"]
        history = investment_debate_state.get("history", "")
        bear_history = investment_debate_state.get("bear_history", "")

        current_response = opponent_argument_or_opening(
            investment_debate_state.get("current_response", ""), "bull analyst"
        )
        instrument_context = get_instrument_context_from_state(state)
        asset_type = state.get("asset_type", "stock")
        target_label = "stock" if asset_type == "stock" else "asset"
        fundamentals_label = (
            "Company fundamentals report"
            if asset_type == "stock"
            else "Asset fundamentals report (may be unavailable for crypto)"
        )

        if get_config().get("research_enabled", False):
            material = _report_material(state)
            market_research_report = material["market"]
            sentiment_report = material["sentiment"]
            news_report = material["news"]
            fundamentals_report = material["fundamentals"]
        else:
            market_research_report = report_or_absent(state["market_report"], "market")
            sentiment_report = report_or_absent(state["sentiment_report"], "sentiment")
            news_report = report_or_absent(state["news_report"], "news")
            fundamentals_report = report_or_absent(
                state["fundamentals_report"], "fundamentals"
            )

        prompt = f"""You are a Bear Analyst making the case against investing in the {target_label}. Your goal is to present a well-reasoned argument emphasizing risks, challenges, and negative indicators. Leverage the provided research and data to highlight potential downsides and counter bullish arguments effectively.

Key points to focus on:

- Risks and Challenges: Highlight factors like market saturation, financial instability, or macroeconomic threats that could hinder the stock's performance.
- Competitive Weaknesses: Emphasize vulnerabilities such as weaker market positioning, declining innovation, or threats from competitors.
- Negative Indicators: Use evidence from financial data, market trends, or recent adverse news to support your position.
- Bull Counterpoints: Critically analyze the bull argument with specific data and sound reasoning, exposing weaknesses or over-optimistic assumptions.
- Engagement: Present your argument in a conversational style, directly engaging with the bull analyst's points and debating effectively rather than simply listing facts.

Resources available:

{instrument_context}
Market research report: {market_research_report}
Social media sentiment report: {sentiment_report}
Latest world affairs news: {news_report}
{fundamentals_label}: {fundamentals_report}
Conversation history of the debate: {history}
Last bull argument: {current_response}
Use this information to deliver a compelling bear argument, refute the bull's claims, and engage in a dynamic debate that demonstrates the risks and weaknesses of investing in the {target_label}.
""" + get_language_instruction()

        if get_config().get("research_enabled", False):
            quality_block = render_quality_summary(state)
            if quality_block:
                prompt = f"{prompt}\n\n{quality_block}"

        response = llm.invoke(prompt)

        argument = f"Bear Analyst: {extract_visible_text(response.content)}"

        new_investment_debate_state = {
            "history": history + "\n" + argument,
            "bear_history": bear_history + "\n" + argument,
            "bull_history": investment_debate_state.get("bull_history", ""),
            "current_response": argument,
            "count": investment_debate_state["count"] + 1,
        }

        return {"investment_debate_state": new_investment_debate_state}

    return bear_node
