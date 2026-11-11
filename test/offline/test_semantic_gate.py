"""Prompt-change gate logic (REQ-GOV-003).

The gate is exercised without git by passing the changed-file list and the
unified diff to the pure helpers.
"""

import pytest

from scripts.check_semantic_gate import gate_errors, prompt_changed

ANALYST = "src/tradingagents/agents/analysts/market_analyst.py"
LOGBOOK = "docs/architecture/evaluation-logbook.md"
VERSION = "prompts/prompt_v1.2.yaml"


@pytest.mark.unit
def test_non_prompt_analyst_change_is_not_flagged():
    """An import/wiring change in an analyst file is not a prompt change."""
    diff = "+    return guard_analyst(analyst='market', report_key='market_report', node=node)"
    assert not prompt_changed([ANALYST], diff)
    assert gate_errors([ANALYST], diff) == []


@pytest.mark.unit
def test_embedded_prompt_line_change_triggers_the_gate():
    """A changed system-message line is a prompt change."""
    diff = '+            """You are a trading assistant tasked with analyzing financial markets."""'
    assert prompt_changed([ANALYST], diff)
    assert gate_errors([ANALYST], diff)


@pytest.mark.unit
def test_prompt_file_change_needs_log_version_and_pass():
    """A prompts/ change without the logbook/version/PASS fails."""
    errors = gate_errors(["prompts/prompt_notes.yaml"], "+prompt text")
    assert any("logbook" in error for error in errors)
    assert any("version bump" in error for error in errors)
    assert any("EVA-" in error for error in errors)
    assert any("Verdict: PASS" in error for error in errors)


@pytest.mark.unit
def test_complete_prompt_change_passes():
    """Logbook EVA PASS plus a version bump satisfies the gate."""
    files = [VERSION, LOGBOOK]
    diff = (
        "+version: \"1.2\"\n"
        "+### EVA-2026-11-11-02 — Prompt budget change\n"
        "+- Verdict: PASS\n"
    )
    assert gate_errors(files, diff) == []
