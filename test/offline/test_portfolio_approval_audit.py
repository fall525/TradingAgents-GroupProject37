"""Business approval events remain separate from technical run outcomes."""

import contextvars
import json
from unittest.mock import Mock

import pytest

from cli.audit import AuditSession, classify_outcome, render_markdown
from cli.stats_handler import StatsCallbackHandler
from tradingagents.reliability import (
    ErrorCategory,
    RecoveryBudget,
    current_recovery_budget,
    record_fallback,
    record_reliability,
    reliability_scope,
)

STATUSES = ("approved", "review_required", "blocked")
ADVISORY = {"final_trade_decision": "Rating: Buy", "final_rating": "Buy"}


def begin(root, name="run"):
    return AuditSession.begin(
        run_dir=root / name,
        descriptor={"run_id": name, "ticker": "DEMO", "trade_date": "2026-11-01"},
        config={"results_dir": str(root), "llm_provider": "openai"},
        stats_handler=StatsCallbackHandler(),
    )


def expected_counts(*statuses):
    return {
        "attempts": len(statuses),
        "counts": {status: statuses.count(status) for status in STATUSES},
        "last_status": statuses[-1],
    }


def assert_artifacts_match(session, facts):
    folder = session.run_dir / "audit"
    assert json.loads((folder / "run_audit.json").read_text()) == facts
    assert (folder / "run_audit.md").read_text() == render_markdown(facts)


@pytest.mark.parametrize("status", STATUSES)
def test_each_approval_result_is_observed_without_reclassifying_analysis(tmp_path, status):
    before = current_recovery_budget()
    session = begin(tmp_path)
    record_reliability("portfolio_approval", status=status)
    facts = session.finish(status=classify_outcome(ADVISORY), final_state=ADVISORY)

    assert facts["portfolio_approval"] == expected_counts(status)
    assert facts["run"]["status"] == "success"
    assert facts["result"] == {"final_rating": "Buy", "has_final_decision": True}
    assert facts["reliability"]["sources"] == []
    assert facts["reliability"]["errors"] == []
    assert facts["reliability"]["technical_fallback_count"] == 0
    assert current_recovery_budget() is before
    assert_artifacts_match(session, facts)


def test_counts_and_last_status_do_not_mix_with_data_or_fallback_events(tmp_path):
    session = begin(tmp_path)
    statuses = ("approved", "blocked", "review_required", "approved")
    for status in statuses:
        record_reliability("portfolio_approval", status=status)
    record_reliability("source", operation="get_stock_data", vendor="yfinance", status="success")
    record_fallback(component="Trader", operation="proposal", from_target="structured",
                    to_target="free_text", reason_category=ErrorCategory.SCHEMA_PARSE)
    facts = session.finish(status="success", final_state=ADVISORY)

    assert facts["portfolio_approval"] == expected_counts(*statuses)
    assert facts["reliability"]["sources"] == [
        {"operation": "get_stock_data", "vendor": "yfinance", "status": "success", "count": 1},
    ]
    assert facts["reliability"]["technical_fallback_count"] == 1
    assert_artifacts_match(session, facts)


def test_no_approval_event_preserves_the_existing_document_shape(tmp_path):
    session = begin(tmp_path)
    running = json.loads((session.run_dir / "audit/run_audit.json").read_text())
    facts = session.finish(status="success", final_state=ADVISORY)

    assert set(running) == set(facts) == {
        "schema_version", "run", "config", "usage", "reliability", "result", "artifacts",
    }
    assert "portfolio_approval" not in facts
    assert_artifacts_match(session, facts)


def test_invalid_statuses_are_ignored_without_storing_raw_event_values(tmp_path):
    session = begin(tmp_path)
    for value in (None, [], {}, True, 1, "APPROVED", "CANARY private status"):
        record_reliability("portfolio_approval", status=value)
    facts = session.finish(status="success", final_state=ADVISORY)

    assert "portfolio_approval" not in facts
    assert "CANARY" not in json.dumps(facts)
    assert_artifacts_match(session, facts)


def test_event_payload_never_persists_account_values_or_review_text(tmp_path):
    session = begin(tmp_path)
    record_reliability(
        "portfolio_approval", status="review_required",
        cash="CANARY account balance", shares="CANARY holding", price="CANARY price",
        snapshot_id="CANARY snapshot", reviewer="CANARY person",
        review_reason="CANARY private narrative", account={"secret": "CANARY"},
    )
    facts = session.finish(status="success", final_state=ADVISORY)

    assert facts["portfolio_approval"] == expected_counts("review_required")
    assert "CANARY" not in json.dumps(facts)
    for path in (session.run_dir / "audit").iterdir():
        assert "CANARY" not in path.read_text()
    assert_artifacts_match(session, facts)


@pytest.mark.parametrize("error_type,run_status", [(RuntimeError, "failed"),
                                                 (KeyboardInterrupt, "interrupted")])
def test_approval_evidence_survives_failed_run_and_scope_is_restored(tmp_path, error_type,
                                                                  run_status):
    before = current_recovery_budget()
    error = error_type("CANARY terminal error")
    session = begin(tmp_path)
    with pytest.raises(error_type) as caught:
        try:
            record_reliability("portfolio_approval", status="blocked")
            raise error
        finally:
            facts = session.finish(status=run_status, error=error)

    assert caught.value is error
    assert current_recovery_budget() is before
    assert facts["run"]["status"] == run_status
    assert facts["portfolio_approval"] == expected_counts("blocked")
    assert facts["result"]["final_rating"] is None
    assert "CANARY" not in json.dumps(facts)
    assert_artifacts_match(session, facts)


def test_failed_audit_write_keeps_business_count_and_closes_scope(tmp_path, monkeypatch):
    before = current_recovery_budget()
    monkeypatch.setattr(AuditSession, "_write", Mock(side_effect=OSError("CANARY write failure")))
    session = begin(tmp_path)
    record_reliability("portfolio_approval", status="blocked")
    facts = session.finish(status="failed", error=RuntimeError("Business run failed"))

    assert current_recovery_budget() is before
    assert facts["run"]["status"] == "failed"
    assert facts["run"]["audit_status"] == "incomplete"
    assert facts["portfolio_approval"] == expected_counts("blocked")
    assert "CANARY" not in json.dumps(facts)


def test_consecutive_runs_and_outer_observer_keep_separate_counts(tmp_path):
    outer_events = []
    with reliability_scope(RecoveryBudget(1), outer_events.append):
        outer_budget = current_recovery_budget()
        first = begin(tmp_path, "first")
        record_reliability("portfolio_approval", status="approved")
        first_facts = first.finish(status="success", final_state=ADVISORY)
        first_bytes = (first.run_dir / "audit/run_audit.json").read_bytes()
        assert current_recovery_budget() is outer_budget

        record_reliability("portfolio_approval", status="blocked")
        assert outer_events == [{"kind": "portfolio_approval", "status": "blocked"}]

        second = begin(tmp_path, "second")
        running = json.loads((second.run_dir / "audit/run_audit.json").read_text())
        assert "portfolio_approval" not in running
        record_reliability("portfolio_approval", status="review_required")
        second_facts = second.finish(status="success", final_state=ADVISORY)
        assert current_recovery_budget() is outer_budget

    assert first_facts["portfolio_approval"] == expected_counts("approved")
    assert second_facts["portfolio_approval"] == expected_counts("review_required")
    assert (first.run_dir / "audit/run_audit.json").read_bytes() == first_bytes
    assert_artifacts_match(first, first_facts)
    assert_artifacts_match(second, second_facts)


def test_late_event_in_copied_context_cannot_reopen_finished_session(tmp_path):
    session = begin(tmp_path)
    record_reliability("portfolio_approval", status="approved")
    copied = contextvars.copy_context()
    facts = session.finish(status="success", final_state=ADVISORY)
    copied.run(record_reliability, "portfolio_approval", status="blocked")

    assert facts["portfolio_approval"] == expected_counts("approved")
    assert session._facts("success", ADVISORY)["portfolio_approval"] == expected_counts("approved")
    assert session.finish(status="failed") is facts
    assert_artifacts_match(session, facts)
