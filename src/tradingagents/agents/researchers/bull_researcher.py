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
    build_research_state,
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


def create_bull_researcher(llm):
    def bull_node(state) -> dict:
        investment_debate_state = state["investment_debate_state"]
        history = investment_debate_state.get("history", "")
        bull_history = investment_debate_state.get("bull_history", "")

        current_response = opponent_argument_or_opening(
            investment_debate_state.get("current_response", ""), "bear analyst"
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
            # S2-B-1: initialize the snapshot on the first turn; reuse the stored
            # one afterwards so its snapshot_id stays stable across debate rounds.
            research_state = state.get("research_state")
            if research_state is None:
                research_state = build_research_state(state, phase="opening")
            else:
                # Reusing a stored snapshot: verify it still matches this run
                # before the brief is used or the model is called (S2-B-1).
                # Any non-None value is validated, including an explicit {} or
                # [], so a malformed snapshot cannot bypass the check.
                validate_research_state(state, research_state)
            shared_brief = render_shared_brief(research_state["shared_brief"])

        claim_record = None
        is_opening = research_state is not None and not has_opening(research_state, "bull")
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
                    research_state, "bull", cross_round,
                    quality_block=render_quality_summary(state),
                )

        # Opening / legacy prompt: history and current_response are inline before
        # the closing instruction (pre-Step-5 order). Cross turns replace them
        # with the deterministic cross block instead.
        history_line = (
            "" if cross_block
            else f"Conversation history of the debate: {history}\n"
                 f"Last bear argument: {current_response}\n"
        )
        prompt = f"""You are a Bull Analyst advocating for investing in the {target_label}. Your task is to build a strong, evidence-based case emphasizing growth potential, competitive advantages, and positive market indicators. Leverage the provided research and data to address concerns and counter bearish arguments effectively.

Key points to focus on:
- Growth Potential: Highlight the company's market opportunities, revenue projections, and scalability.
- Competitive Advantages: Emphasize factors like unique products, strong branding, or dominant market positioning.
- Positive Indicators: Use financial health, industry trends, and recent positive news as evidence.
- Bear Counterpoints: Critically analyze the bear argument with specific data and sound reasoning, addressing concerns thoroughly and showing why the bull perspective holds stronger merit.
- Engagement: Present your argument in a conversational style, engaging directly with the bear analyst's points and debating effectively rather than just listing data.

Resources available:
{instrument_context}
Market research report: {market_research_report}
Social media sentiment report: {sentiment_report}
Latest world affairs news: {news_report}
{fundamentals_label}: {fundamentals_report}
{history_line}{"Use this information to deliver a compelling bull argument, refute the bear's concerns, and engage in a dynamic debate that demonstrates the strengths of the bull position."}
""" + get_language_instruction()

        if cross_block:
            # Deterministic cross-round material replaces the full debate history.
            prompt = f"{prompt}\n\n{cross_block}"
        elif get_config().get("research_enabled", False):
            quality_block = render_quality_summary(state)
            if quality_block:
                prompt = f"{prompt}\n\n{quality_block}"
            if shared_brief:
                prompt = f"{prompt}\n\n{shared_brief}"

        reports = {
            "market_report": state.get("market_report", ""),
            "sentiment_report": state.get("sentiment_report", ""),
            "news_report": state.get("news_report", ""),
            "fundamentals_report": state.get("fundamentals_report", ""),
        }
        if get_config().get("research_enabled", False):
            claim_record, research_state = record_opening_turn(
                llm,
                prompt,
                research_state,
                reports,
                state.get("analyst_quality"),
                analyst="bull",
                cross_round=cross_round,
            )
            if cross_round >= 1:
                research_state = record_assignment_response(
                    research_state, cross_round, "bull", claim_record["original_reply"]
                )
            argument_text = claim_record["argument"]
        else:
            argument_text = extract_visible_text(llm.invoke(prompt).content)

        argument = f"Bull Analyst: {argument_text}"
        new_count = investment_debate_state["count"] + 1

        new_investment_debate_state = {
            "history": history + "\n" + argument,
            "bull_history": bull_history + "\n" + argument,
            "bear_history": investment_debate_state.get("bear_history", ""),
            "current_response": argument,
            "count": new_count,
        }

        result = {"investment_debate_state": new_investment_debate_state}
        if research_state is not None:
            result["research_state"] = record_turn(
                research_state, "bull", new_count, max_cross_rounds
            )
        return result

    return bull_node
