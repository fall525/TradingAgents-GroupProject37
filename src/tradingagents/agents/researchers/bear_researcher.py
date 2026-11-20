from tradingagents.agents.context import (
    get_instrument_context_from_state,
    get_language_instruction,
    opponent_argument_or_opening,
    report_or_absent,
)
from tradingagents.agents.research_support.claims import record_opening_turn
from tradingagents.agents.research_support.quality import (
    evaluate_analyst_quality,
    render_report_material,
)
from tradingagents.agents.research_support.research_state import (
    assign_cross_round,
    completed_cross_rounds,
    has_opening,
    record_assignment_response,
    record_turn,
    render_cross_turn_prompt,
    render_shared_brief,
    report_material_text,
    research_max_cross_rounds,
    validate_research_state,
)
from tradingagents.dataflows.config import get_config
from tradingagents.guardrails import render_quality_summary
from tradingagents.message_content import extract_visible_text


def _report_material(state) -> dict:
    """Per-analyst report strings, filtered through the shared quality evaluator.

    Enhanced mode only. Reads ``analyst_quality`` read-only; a report-level
    error, a missing/empty report, or absent quality metadata is not supplied
    as directional evidence. Each report's future-dated passages are masked
    out (S2-B-1) so a filtered passage cannot re-enter through this section.
    """
    trade_date = state.get("trade_date", "")
    reports = {
        "market_report": report_material_text(state.get("market_report", ""), trade_date),
        "sentiment_report": report_material_text(state.get("sentiment_report", ""), trade_date),
        "news_report": report_material_text(state.get("news_report", ""), trade_date),
        "fundamentals_report": report_material_text(state.get("fundamentals_report", ""), trade_date),
    }
    results = evaluate_analyst_quality(
        state.get("analyst_quality"),
        reports,
        symbol=state.get("company_of_interest"),
        trade_date=trade_date,
    )
    return render_report_material(results)


def create_bear_researcher(llm):
    def bear_node(state) -> dict:
        investment_debate_state = state["investment_debate_state"]
        # The audit history is always the real one; only the *prompt* history is
        # neutralised for Bear's opening (opening independence).
        real_history = investment_debate_state.get("history", "")
        history = real_history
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

        research_state = None
        shared_brief = ""
        if get_config().get("research_enabled", False):
            research_state = state.get("research_state")
            if research_state is not None:
                # Reusing a stored snapshot (e.g. a resume that lands directly on
                # Bear): verify it still matches this run before the brief is used
                # or the model is called (S2-B-1). Any non-None value is validated,
                # including an explicit {} or [], so a malformed snapshot cannot
                # bypass the check or raise later instead of a clean ValueError.
                validate_research_state(state, research_state)
            # Opening independence: on Bear's first completed turn the opening is
            # assembled from the shared brief alone, not from Bull's opening,
            # current_response, or the debate history.
            if not has_opening(research_state or {}, "bear"):
                history = "(The debate is opening; no prior turns to draw on.)"
                current_response = "(The bull analyst has not spoken yet — open with your own case.)"

        is_opening = research_state is not None and not has_opening(research_state, "bear")
        max_cross_rounds = None
        cross_round = 0
        cross_block = ""
        if research_state is not None:
            max_cross_rounds = research_state.get("max_cross_rounds") or research_max_cross_rounds()
            if not is_opening:
                cross_round = completed_cross_rounds(investment_debate_state["count"]) + 1
                research_state = assign_cross_round(research_state, cross_round)
                # Cross turns are built deterministically from research_state:
                # brief, own accepted claims, newly accepted opposing claims and
                # frozen assignments (each with excerpts), plus quality limits.
                cross_block = render_cross_turn_prompt(
                    research_state, "bear", cross_round,
                    quality_block=render_quality_summary(state),
                )

        # Opening / legacy prompt: history and current_response are inline before
        # the closing instruction (pre-Step-5 order). Cross turns replace them
        # with the deterministic cross block instead.
        history_line = (
            "" if cross_block
            else f"Conversation history of the debate: {history}\n"
                 f"Last bull argument: {current_response}\n"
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
{history_line}{"Use this information to deliver a compelling bear argument, refute the bull's claims, and engage in a dynamic debate that demonstrates the risks and weaknesses of investing in the " + target_label + "."}
""" + get_language_instruction()

        if cross_block:
            # Deterministic cross-round material replaces the full debate history.
            prompt = f"{prompt}\n\n{cross_block}"
        elif get_config().get("research_enabled", False):
            quality_block = render_quality_summary(state)
            if quality_block:
                prompt = f"{prompt}\n\n{quality_block}"
            if research_state:
                shared_brief = render_shared_brief(research_state["shared_brief"])
                prompt = f"{prompt}\n\n{shared_brief}"

        reports = {
            "market_report": state.get("market_report", ""),
            "sentiment_report": state.get("sentiment_report", ""),
            "news_report": state.get("news_report", ""),
            "fundamentals_report": state.get("fundamentals_report", ""),
        }
        if get_config().get("research_enabled", False) and research_state is not None:
            claim_record, research_state = record_opening_turn(
                llm,
                prompt,
                research_state,
                reports,
                state.get("analyst_quality"),
                analyst="bear",
                cross_round=cross_round,
            )
            if cross_round >= 1:
                research_state = record_assignment_response(
                    research_state, cross_round, "bear", claim_record["original_reply"]
                )
            argument_text = claim_record["argument"]
        else:
            argument_text = extract_visible_text(llm.invoke(prompt).content)

        argument = f"Bear Analyst: {argument_text}"
        new_count = investment_debate_state["count"] + 1

        new_investment_debate_state = {
            "history": real_history + "\n" + argument,
            "bear_history": bear_history + "\n" + argument,
            "bull_history": investment_debate_state.get("bull_history", ""),
            "current_response": argument,
            "count": new_count,
        }

        result = {"investment_debate_state": new_investment_debate_state}
        if research_state is not None:
            result["research_state"] = record_turn(
                research_state, "bear", new_count, max_cross_rounds
            )
        return result

    return bear_node
