"""Negative controls for the owned requirement registry and structural verifier."""

import importlib.util
import json
from copy import deepcopy
from pathlib import Path
from shutil import copy2

import pytest

ROOT = Path(__file__).resolve().parents[2]
SPEC = importlib.util.spec_from_file_location("stage3_registry_check", ROOT / "tools/check_stage03.py")
CHECKER = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(CHECKER)


def registry():
    return json.loads((ROOT / "docs/stage03/governance/requirements.yaml").read_text())


def test_owned_registry_and_existing_factory_interfaces_pass():
    assert CHECKER.check(ROOT)["status"] == "passed"


def test_duplicate_requirement_ids_are_rejected():
    value = registry()
    value["requirements"].append(deepcopy(value["requirements"][0]))
    with pytest.raises(ValueError, match="Duplicate"):
        CHECKER.check(ROOT, value)


def test_registry_cannot_replace_an_owned_module_with_an_external_path():
    value = registry()
    value["requirements"][0]["enforcement"] = "../outside.py"
    with pytest.raises(ValueError, match="outside"):
        CHECKER.check(ROOT, value)


def test_missing_test_reference_is_rejected():
    value = registry()
    value["requirements"][0]["tests"] = ["test/offline/test_stage3_unavailable.py"]
    with pytest.raises(ValueError, match="unavailable"):
        CHECKER.check(ROOT, value)


@pytest.mark.parametrize("field,value", [("priority", "unknown"), ("statement", ""),
                                       ("type", "unclassified")])
def test_invalid_registry_values_fail_schema_validation(field, value):
    data = registry()
    data["requirements"][0][field] = value
    with pytest.raises(ValueError):
        CHECKER.check(ROOT, data)


def test_boolean_is_not_an_integer_acceptance_threshold():
    data = registry()
    data["requirements"][0]["fit_criterion"]["threshold"] = True
    with pytest.raises(ValueError, match="integer"):
        CHECKER.check(ROOT, data)


def test_schema_checker_refuses_unsupported_keywords():
    with pytest.raises(ValueError, match="unsupported"):
        CHECKER.validate({}, {"allOf": []})


def verifier_fixture(tmp_path):
    data = registry()
    files = {"docs/stage03/governance/requirements.yaml", "docs/stage03/governance/req-schema.json"}
    for requirement in data["requirements"]:
        files.add(requirement["enforcement"])
        files.update(requirement["tests"])
    files.update("src/tradingagents/agents/" + name for name in [
        "trader/trader.py", "risk_mgmt/aggressive_debator.py", "risk_mgmt/conservative_debator.py",
        "risk_mgmt/neutral_debator.py"])
    for relative in files:
        target = tmp_path / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        copy2(ROOT / relative, target)
    return tmp_path


@pytest.mark.parametrize("statement", ["import requests", "from httpx import Client",
                                      "from tradingagents.graph import setup"])
def test_direct_network_and_graph_imports_are_detected(tmp_path, statement):
    root = verifier_fixture(tmp_path)
    path = root / "src/tradingagents/agents/stage3_voting.py"
    path.write_text(path.read_text() + "\n" + statement + "\n")
    with pytest.raises(ValueError, match="dependency|boundary"):
        CHECKER.check(root)


def test_factory_signature_drift_is_detected(tmp_path):
    root = verifier_fixture(tmp_path)
    path = root / "src/tradingagents/agents/trader/trader.py"
    path.write_text(path.read_text().replace("def create_trader(llm):", "def create_trader(llm, extra):"))
    with pytest.raises(ValueError, match="signature changed"):
        CHECKER.check(root)
