"""Analyst quality envelope and findings (REQ-FR-006, E-1).

Every analyst reports one AnalystReportEnvelope with a fixed 12-field contract;
values are JSON-serializable so the envelope can live in state, in a checkpoint,
and in a quality file. A Finding carries a rule id, a severity, a message and
the evidence text it was derived from.
"""

from typing import Literal

from pydantic import BaseModel, Field


class Finding(BaseModel):
    """One deterministic quality finding (REQ-FR-002..005)."""

    id: str
    severity: Literal["info", "warn", "error"]
    message: str
    evidence: str

    def to_dict(self) -> dict:
        """The finding as a plain, JSON-safe dict."""
        return self.model_dump()


class AnalystReportEnvelope(BaseModel):
    """An analyst's report plus its deterministic quality verdict (REQ-FR-006)."""

    schema_version: str = "1.0"
    analyst: Literal["market", "sentiment", "news", "fundamentals"]
    symbol: str
    trade_date: str
    status: Literal["ok", "partial", "missing", "unknown"]
    report_md: str
    claims: dict = Field(default_factory=dict)
    coverage: dict = Field(default_factory=dict)
    provenance: list[dict] = Field(default_factory=list)
    findings: list[Finding] = Field(default_factory=list)
    metrics: dict = Field(default_factory=dict)
    generated_at: str

    def to_dict(self) -> dict:
        """The envelope as a plain, JSON-safe dict."""
        return self.model_dump()
