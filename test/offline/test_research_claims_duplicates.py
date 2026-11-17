"""S2-S-3: duplicate-claim detection and citation counts.

A claim is a duplicate only when its stance, evidence-id set and normalized text
all match an already-accepted claim. Normalization folds casing and insignificant
whitespace/punctuation but preserves negation, numbers and units, so "not 58"
never collapses onto "58" and "5%" never matches "5". A duplicate stays in the
accepted list for audit and records ``duplicate_of`` (the first claim's id); it
never counts as new evidence. The parse result also exposes separate counts for
unique evidence ids and total citations.

Coverage:

- identical claims are duplicates;
- opposite stances are not duplicates;
- different conclusions citing the same evidence are not duplicates;
- normalized-but-distinct text (negation/numbers/units) is not a duplicate;
- ``unique_evidence_ids`` and ``total_citations`` are separate counts.
"""

from __future__ import annotations

from tradingagents.agents.research_support.claims import (
    OpeningClaim,
    normalize_claim_text,
    parse_opening_claims,
)

MARKET_ID = "market_report:0-10"
OTHER_ID = "market_report:10-20"


def _claim(text, evidence_ids, kind="fact"):
    return OpeningClaim(
        text=text, kind=kind, priority="high", evidence_ids=list(evidence_ids)
    )


def _parse(drafts, analyst="bull", evidence_ids=(MARKET_ID, OTHER_ID)):
    return parse_opening_claims(
        drafts,
        [{"id": cid, "report": "market_report"} for cid in evidence_ids],
        analyst=analyst,
        # No report map -> no fact check -> facts are accepted as before.
    )


# --- Normalization preserves meaning ---------------------------------------


def test_normalization_folds_case_and_whitespace():
    assert normalize_claim_text("  RSI   Was 58 ") == normalize_claim_text(
        "rsi was 58"
    )


def test_normalization_preserves_negation():
    assert normalize_claim_text("RSI was 58") != normalize_claim_text("RSI was not 58")


def test_normalization_preserves_numbers_and_units():
    assert normalize_claim_text("margin is 5%") != normalize_claim_text("margin is 5")
    assert normalize_claim_text("closed at 100.5") != normalize_claim_text(
        "closed at 100"
    )


# --- Identical claims ------------------------------------------------------


def test_identical_claims_second_is_duplicate_of_first():
    result = _parse(
        [
            _claim("Momentum is constructive", [MARKET_ID]),
            _claim("momentum   is constructive", [MARKET_ID]),
        ]
    )
    accepted = result["accepted"]
    assert len(accepted) == 2
    assert "duplicate_of" not in accepted[0]
    assert accepted[1]["duplicate_of"] == accepted[0]["id"]


def test_evidence_id_order_does_not_defeat_duplicate_detection():
    result = _parse(
        [
            _claim("Trend holds", [MARKET_ID, OTHER_ID]),
            _claim("Trend holds", [OTHER_ID, MARKET_ID]),
        ]
    )
    assert result["accepted"][1]["duplicate_of"] == result["accepted"][0]["id"]


# --- Opposite stances ------------------------------------------------------


def test_opposite_stances_are_not_duplicates():
    bull = _parse([_claim("Momentum is constructive", [MARKET_ID])], analyst="bull")
    bear = _parse([_claim("Momentum is constructive", [MARKET_ID])], analyst="bear")
    # Same evidence and text, but opposite stance -> neither is a duplicate.
    assert "duplicate_of" not in bull["accepted"][0]
    assert "duplicate_of" not in bear["accepted"][0]
    assert bull["accepted"][0]["stance"] == "bullish"
    assert bear["accepted"][0]["stance"] == "bearish"


# --- Same evidence, different conclusions ----------------------------------


def test_different_conclusions_same_evidence_are_not_duplicates():
    result = _parse(
        [
            _claim("RSI 58 signals strength", [MARKET_ID]),
            _claim("RSI 58 signals exhaustion", [MARKET_ID]),
        ]
    )
    assert all("duplicate_of" not in c for c in result["accepted"])


def test_different_evidence_same_text_is_not_duplicate():
    result = _parse(
        [
            _claim("Trend holds", [MARKET_ID]),
            _claim("Trend holds", [OTHER_ID]),
        ]
    )
    assert all("duplicate_of" not in c for c in result["accepted"])


def test_negated_text_is_not_duplicate_of_positive():
    result = _parse(
        [
            _claim("The RSI was 58", [MARKET_ID]),
            _claim("The RSI was not 58", [MARKET_ID]),
        ]
    )
    assert all("duplicate_of" not in c for c in result["accepted"])


# --- Separate counts -------------------------------------------------------


def test_unique_evidence_ids_and_total_citations_are_separate():
    result = _parse(
        [
            _claim("Trend holds", [MARKET_ID]),
            _claim("Volume expands", [MARKET_ID, OTHER_ID]),
        ]
    )
    # Two citations to MARKET_ID are two total citations but one unique id;
    # the second claim adds OTHER_ID.
    assert result["total_citations"] == 3
    assert result["unique_evidence_ids"] == 2


def test_counts_exclude_rejected_claims():
    result = parse_opening_claims(
        [
            _claim("Trend holds", [MARKET_ID]),
            OpeningClaim(
                text="uncited",
                kind="fact",
                priority="high",
                evidence_ids=[],
            ),
        ],
        [{"id": MARKET_ID, "report": "market_report"}],
        analyst="bull",
    )
    assert result["total_citations"] == 1
    assert result["unique_evidence_ids"] == 1


def test_duplicate_still_counts_its_citations():
    """A duplicate stays in accepted for audit, so its citation is counted."""
    result = _parse(
        [
            _claim("Trend holds", [MARKET_ID]),
            _claim("trend holds", [MARKET_ID]),
        ]
    )
    assert result["total_citations"] == 2
    assert result["unique_evidence_ids"] == 1


# --- Duplicate vs per-turn budget ordering ---------------------------------


def test_duplicate_does_not_consume_budget_and_keeps_later_unique_claim():
    """A duplicate between two unique claims must not cost budget.

    A=unique, duplicate of A, B=unique, with max_new_claims_per_turn=2:
    A and B consume the two budget slots; the duplicate does not, so B is
    accepted while A, the duplicate (with duplicate_of=A) and B all remain in
    accepted for audit.
    """
    result = parse_opening_claims(
        [
            _claim("Trend holds", [MARKET_ID]),
            _claim("trend holds", [MARKET_ID]),
            _claim("Volume expands", [OTHER_ID]),
        ],
        [
            {"id": MARKET_ID, "report": "market_report"},
            {"id": OTHER_ID, "report": "market_report"},
        ],
        analyst="bull",
        max_new_claims_per_turn=2,
    )

    accepted = result["accepted"]
    texts = [c["text"] for c in accepted]
    assert texts == ["Trend holds", "trend holds", "Volume expands"]

    a, dup_a, b = accepted
    assert "duplicate_of" not in a
    assert "duplicate_of" not in b
    assert dup_a["duplicate_of"] == a["id"]

    # Only A and B are new claims; B is not rejected as over budget.
    assert result["rejected"] == []
    assert b["text"] == "Volume expands"


def test_budget_rejected_claim_is_not_registered_as_duplicate_origin():
    """A claim rejected as over budget must not become a duplicate origin.

    With max_new_claims_per_turn=1: A is accepted, B is rejected as
    over_claim_budget, and a normalized duplicate of B must also be rejected as
    over_claim_budget -- never accepted, and never pointing duplicate_of at the
    rejected B.
    """
    result = parse_opening_claims(
        [
            _claim("Trend holds", [MARKET_ID]),
            _claim("Volume expands", [OTHER_ID]),
            _claim("volume expands", [OTHER_ID]),
        ],
        [
            {"id": MARKET_ID, "report": "market_report"},
            {"id": OTHER_ID, "report": "market_report"},
        ],
        analyst="bull",
        max_new_claims_per_turn=1,
    )

    accepted = result["accepted"]
    assert [c["text"] for c in accepted] == ["Trend holds"]

    rejected = result["rejected"]
    assert [r["text"] for r in rejected] == ["Volume expands", "volume expands"]
    assert all(r["reason"] == "over_claim_budget" for r in rejected)
    # B was never accepted, so no accepted claim references it.
    assert all("duplicate_of" not in c for c in accepted)


