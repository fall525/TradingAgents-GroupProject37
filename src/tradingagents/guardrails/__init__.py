"""Analyst-layer quality guardrails (Stage 1).

Deterministic checks, ledger, envelopes, rendering and send-time compaction for
the four upstream analysts. See REQ-FR-001..008, REQ-COST-001, REQ-INV-001..007.
"""

from tradingagents.guardrails.ledger import classify

__all__ = ["classify"]
