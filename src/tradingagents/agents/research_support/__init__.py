"""Stage 2 research support: shared quality filtering for Bull and Bear."""

from tradingagents.agents.research_support.quality import (
    evaluate_analyst_quality,
    evaluate_analyst_report,
    render_report_material,
)
from tradingagents.agents.research_support.research_state import (
    RESEARCH_SCHEMA_VERSION,
    build_research_state,
    has_opening,
    record_opening,
    record_opening_claims,
    render_manager_evidence_block,
    render_shared_brief,
    report_material_text,
)

__all__ = [
    "RESEARCH_SCHEMA_VERSION",
    "build_research_state",
    "evaluate_analyst_quality",
    "evaluate_analyst_report",
    "has_opening",
    "record_opening",
    "record_opening_claims",
    "render_manager_evidence_block",
    "render_report_material",
    "render_shared_brief",
    "report_material_text",
]
