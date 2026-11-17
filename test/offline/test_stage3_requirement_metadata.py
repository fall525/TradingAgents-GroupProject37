"""Lifecycle and source negative controls for the Stage 3 requirement registry."""

import importlib.util
import json
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
GOVERNANCE = ROOT / "docs/stage03/governance"
SPEC = importlib.util.spec_from_file_location(
    "stage3_metadata_registry_check", ROOT / "tools/check_stage03.py"
)
CHECKER = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(CHECKER)


def registry():
    return json.loads((GOVERNANCE / "requirements.yaml").read_text(encoding="utf-8"))


def test_complete_metadata_registry_passes_actual_checker():
    result = CHECKER.check(ROOT)
    assert result["status"] == "passed"
    assert result["requirements"] == len(registry()["requirements"])


@pytest.mark.parametrize("field", ["status", "rationale", "sources", "depends_on", "applicability"])
def test_missing_requirement_metadata_is_rejected(field):
    data = registry()
    del data["requirements"][0][field]
    with pytest.raises(ValueError, match="required field missing"):
        CHECKER.check(ROOT, data)


@pytest.mark.parametrize("status", ["", "unknown", "approved"])
def test_unsupported_lifecycle_status_is_rejected(status):
    data = registry()
    data["requirements"][0]["status"] = status
    with pytest.raises(ValueError, match="invalid enum"):
        CHECKER.check(ROOT, data)


@pytest.mark.parametrize("sources", [[], ["docs/stage03/Stage03_Group37_EN.md#missing-section"],
                                   ["../outside.md#requirements"]])
def test_empty_or_unrecognized_source_references_are_rejected(sources):
    data = registry()
    data["requirements"][0]["sources"] = sources
    with pytest.raises(ValueError, match="array too short|invalid enum"):
        CHECKER.check(ROOT, data)


def test_dependency_outside_the_owned_requirement_ids_is_rejected():
    data = registry()
    data["requirements"][0]["depends_on"] = ["S3-UNKNOWN-1"]
    with pytest.raises(ValueError, match="invalid enum"):
        CHECKER.check(ROOT, data)


def test_removing_a_dependency_target_is_rejected():
    data = registry()
    target = next(row for row in data["requirements"] if row["depends_on"])["depends_on"][0]
    data["requirements"] = [row for row in data["requirements"] if row["id"] != target]
    with pytest.raises(ValueError, match="array too short"):
        CHECKER.check(ROOT, data)


def test_unrecognized_applicability_is_rejected():
    data = registry()
    data["requirements"][0]["applicability"] = "optional_guard"
    with pytest.raises(ValueError, match="invalid enum"):
        CHECKER.check(ROOT, data)


def test_schema_owns_the_complete_dependency_target_set():
    data = registry()
    schema = json.loads((GOVERNANCE / "req-schema.json").read_text(encoding="utf-8"))
    items = schema["properties"]["requirements"]["items"]
    owned = {row["id"] for row in data["requirements"]}
    assert set(items["properties"]["id"]["enum"]) == owned
    assert set(items["properties"]["depends_on"]["items"]["enum"]) == owned
    assert schema["properties"]["requirements"]["minItems"] == len(owned)


def test_declared_sources_resolve_to_formal_specification_headings():
    for row in registry()["requirements"]:
        for reference in row["sources"]:
            relative, anchor = reference.split("#", 1)
            source = ROOT / relative
            headings = re.findall(r"^#{1,6}\s+(.+)$", source.read_text(encoding="utf-8"), re.MULTILINE)
            anchors = {
                re.sub(r"\s", "-", re.sub(r"[^\w\s-]", "", heading.lower()))
                for heading in headings
            }
            assert anchor in anchors, reference


def test_repository_derived_sources_resolve_to_existing_baseline_contract_paths():
    for row in registry()["requirements"]:
        for relative in row["baseline_sources"]:
            assert relative.startswith("src/")
            assert (ROOT / relative).is_file(), relative


def test_unrecognized_repository_source_is_rejected():
    data = registry()
    data["requirements"][0]["baseline_sources"] = ["../unknown.py"]
    with pytest.raises(ValueError, match="invalid enum"):
        CHECKER.check(ROOT, data)
