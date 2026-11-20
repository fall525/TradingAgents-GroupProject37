"""S3-H-1: callable receiving examples exercise real Stage 3 components."""

import importlib.util
from pathlib import Path

import pytest


@pytest.mark.parametrize("case,enabled,review", [
    ("normal", True, False), ("review", True, True), ("disabled", False, True),
])
def test_callable_examples_match_their_receiving_contract(case, enabled, review):
    path = Path(__file__).resolve().parents[2] / "examples/stage03_handoff.py"
    spec = importlib.util.spec_from_file_location("stage03_handoff_example", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    receipt = module.example(case)
    assert receipt["stage3_status"] == "READY"
    assert receipt["voting_enabled"] is enabled
    assert receipt["requires_portfolio_review"] is review
    assert receipt["quantity_owner"] == "stage4"
    assert receipt["execution_authorized"] is False
    assert len(receipt) == 17
