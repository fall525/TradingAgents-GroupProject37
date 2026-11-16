"""REQ-GOV-002: audit completeness through real isolated Git comparisons.

All tools, identities, sessions and evidence in these fixtures are synthetic.
The tests do not supply or imply genuine supervised course-use evidence.
"""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import sys
from copy import deepcopy
from pathlib import Path

import pytest
import yaml

CHECKER = Path(__file__).resolve().parents[2] / "scripts/check_ai_use_log.py"
PROJECT = "CS5351 TradingAgents Group Project 37"
LOG = "docs/ai-use-log.yaml"
REF = "workspace:synthetic-fixture/audit"


def entry(entry_id="NEW", paths=None, **changes):
    result = {
        "id": entry_id, "task": "Synthetic audit test only",
        "agent": "opencode", "model": "cityu/CS5351/DeepSeek-V4-Flash",
        "session": "synthetic-fixture-not-course-evidence",
        "changed_paths": ["src/work.py"] if paths is None else paths,
        "verification": ["Synthetic regression fixture"],
        "human_review": "Pending, synthetic fixture only",
    }
    result.update(changes)
    return result


def document(entries):
    return {"schema_version": "1.0", "project": PROJECT, "entries": entries}


class Repo:
    def __init__(self, root, old=None):
        self.root = root
        self.root.mkdir()
        self.env = dict(os.environ, GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull,
                        PYTHONDONTWRITEBYTECODE="1")
        self.hooks = self.root / ".empty-hooks"
        self.hooks.mkdir()
        self.git("init", "-q", "-b", "master")
        self.write("scripts/check_ai_use_log.py", CHECKER.read_bytes())
        self.write("src/base.py", "VALUE = 1\n")
        self.old = deepcopy(old if old is not None else entry("OLD", ["src/base.py"]))
        self.write_log(document([self.old]))
        self.commit("Synthetic baseline")
        self.base = self.git("rev-parse", "HEAD").stdout.strip()

    def git(self, *args):
        return subprocess.run(
            ["git", "-c", f"core.hooksPath={self.hooks}", "-c", "commit.gpgsign=false",
             "-c", "core.autocrlf=false", "-c", "user.name=Synthetic Fixture",
             "-c", "user.email=fixture@example.invalid", *args],
            cwd=self.root, env=self.env, capture_output=True, text=True, check=True,
        )

    def write(self, path, text):
        target = self.root / path
        target.parent.mkdir(parents=True, exist_ok=True)
        if isinstance(text, bytes):
            target.write_bytes(text)
        else:
            target.write_text(text, encoding="utf-8")

    def write_log(self, data):
        self.write(LOG, yaml.safe_dump(data, sort_keys=False))

    def commit(self, subject):
        self.git("add", "--all")
        self.git("commit", "-q", "-m", subject)

    def change(self, record=None, *, raw=None, data=None, files=None):
        for path, text in (files or {"src/work.py": "VALUE = 2\n"}).items():
            self.write(path, text)
        if raw is not None:
            self.write(LOG, raw)
        elif data is not None:
            self.write_log(data)
        elif record is not None:
            self.write_log(document([self.old, record]))
        self.commit("Synthetic test change")

    def check(self, *, success, base=None):
        result = subprocess.run(
            [sys.executable, str(self.root / "scripts/check_ai_use_log.py"), "--base", base or self.base],
            cwd=self.root, env=self.env, capture_output=True, text=True, check=False,
        )
        assert result.returncode == (0 if success else 1), result.stdout + result.stderr
        assert "Traceback" not in result.stderr
        return result


@pytest.fixture
def repo(tmp_path):
    return Repo(tmp_path / "repo")


def proof(record, *, kind="imported_record", content=None):
    result = deepcopy(record)
    path = "docs/code-governance/synthetic-evidence.json"
    if kind == "imported_record":
        result["missing_metadata"] = {
            key: "Unavailable in the imported synthetic source"
            for key in ("model", "session") if record.get(key) is None
        }
        data = content if content is not None else {"schema_version": "1.0", "records": [record]}
        provenance = {"kind": kind, "record_id": record["id"]}
    else:
        result.update(model=None, session=REF, session_kind="workspace",
                      missing_metadata={"model": "Exact synthetic deployment metadata unavailable"})
        data = content if content is not None else {
            "schema_version": "1.0", "reference": REF,
            "session_kind": "workspace", "model_exposure": "unavailable",
        }
        provenance = {"kind": kind, "reference": REF}
    raw = json.dumps(data, sort_keys=True).encode()
    result["provenance"] = {
        **provenance, "evidence_file": path,
        "evidence_sha256": hashlib.sha256(raw).hexdigest(),
    }
    return result, path, raw


def install_proof(repo, record, path, raw):
    repo.change(record, files={"src/work.py": "VALUE = 2\n", path: raw})


def test_complete_record_passes(repo):
    repo.change(entry())
    repo.check(success=True)


def test_actual_tool_and_model_names_are_not_relabelled(repo):
    repo.change(entry(agent="Synthetic actual tool", model="Synthetic actual model"))
    repo.check(success=True)


def test_pending_human_review_is_recorded_without_claiming_approval(repo):
    repo.change(entry(human_review="Pending actual review"))
    repo.check(success=True)


@pytest.mark.parametrize("pattern", ["src/work.py", "src/*.py", "src/**/*.py", "src/**"])
def test_safe_scope_patterns_cover_actual_committed_change(repo, pattern):
    repo.change(entry(paths=[pattern]))
    repo.check(success=True)


def test_component_glob_does_not_cover_nested_path(repo):
    repo.change(entry(paths=["src/*.py"]), files={"src/nested/work.py": "VALUE = 2\n"})
    repo.check(success=False)


def test_recursive_glob_covers_nested_path(repo):
    repo.change(entry(paths=["src/**/*.py"]), files={"src/nested/work.py": "VALUE = 2\n"})
    repo.check(success=True)


def test_scope_matching_is_case_sensitive(repo):
    repo.change(entry(paths=["src/WORK.py"]))
    repo.check(success=False)


def test_missing_log_update_fails(repo):
    repo.change()
    repo.check(success=False)


def test_unchanged_old_record_cannot_cover_this_batch(tmp_path):
    repo = Repo(tmp_path / "repo", old=entry("OLD", ["src/**"]))
    repo.change(entry(paths=["docs/readme.md"]))
    repo.check(success=False)


def test_log_comment_or_header_only_is_not_a_new_audit_record(repo):
    data = document([repo.old])
    data["notes"] = "Synthetic header change only"
    repo.change(data=data)
    repo.check(success=False)


def test_changed_existing_record_can_cover_new_work(repo):
    changed = {**repo.old, "task": "New synthetic batch", "changed_paths": ["src/work.py"]}
    repo.change(data=document([changed]))
    repo.check(success=True)


def test_document_only_batch_does_not_need_a_new_record(repo):
    repo.change(files={"README.md": "Synthetic documentation\n"})
    repo.check(success=True)


def test_empty_paths_are_valid_for_a_planning_only_record(repo):
    repo.change(entry(paths=[]), files={"README.md": "Synthetic planning only\n"})
    repo.check(success=True)


def test_empty_paths_cannot_cover_source_change(repo):
    repo.change(entry(paths=[]))
    repo.check(success=False)


def test_empty_record_list_cannot_pass(repo):
    repo.change(data=document([]))
    repo.check(success=False)


@pytest.mark.parametrize("field,value", [
    ("schema_version", 1.0), ("schema_version", "9.0"),
    ("project", "Different project"), ("project", None),
    ("entries", None), ("entries", "not a list"), ("entries", [None]),
])
def test_invalid_root_fields_fail_cleanly(repo, field, value):
    data = document([repo.old, entry()])
    data[field] = value
    repo.change(data=data)
    repo.check(success=False)


@pytest.mark.parametrize("raw", ["", "[]\n", "false\n", "entries: [\n", "? [unhashable]\n: value\n"])
def test_invalid_yaml_roots_fail_without_tracebacks(repo, raw):
    repo.change(raw=raw)
    repo.check(success=False)


def test_duplicate_yaml_root_key_fails(repo):
    raw = yaml.safe_dump(document([repo.old, entry()]), sort_keys=False)
    repo.change(raw="entries: []\n" + raw)
    repo.check(success=False)


def test_duplicate_yaml_entry_key_fails(repo):
    raw = yaml.safe_dump(document([repo.old, entry()]), sort_keys=False)
    assert raw.count("- id: NEW\n") == 1
    repo.change(raw=raw.replace("- id: NEW\n", "- id: NEW\n  id: DUPLICATE\n"))
    repo.check(success=False)


def test_duplicate_entry_ids_fail(repo):
    repo.change(data=document([repo.old, entry("OLD")]))
    repo.check(success=False)


@pytest.mark.parametrize("field", ["id", "task", "agent", "model", "session",
                                   "changed_paths", "verification", "human_review"])
def test_required_entry_field_cannot_be_omitted(repo, field):
    current = entry()
    del current[field]
    repo.change(current)
    repo.check(success=False)


@pytest.mark.parametrize("field,value", [
    ("id", ""), ("task", " "), ("agent", None), ("model", ""),
    ("session", " "), ("changed_paths", "src/**"), ("changed_paths", [1]),
    ("verification", []), ("verification", "passed"), ("verification", [None]),
    ("human_review", ""), ("human_review", []),
])
def test_invalid_entry_field_types_fail_cleanly(repo, field, value):
    repo.change(entry(**{field: value}))
    repo.check(success=False)


@pytest.mark.parametrize("path", ["../outside", "/absolute", "src/../work.py", "src\\work.py",
                                  "src//work.py", "src/work.py/", "C:/source.py", "."])
def test_changed_records_cannot_add_unsafe_scope_paths(repo, path):
    repo.change(entry(paths=[path, "src/work.py"]))
    repo.check(success=False)


def test_unchanged_legacy_outside_description_is_preserved(tmp_path):
    old = entry("OLD", ["src/base.py", "../../report.md (outside repository)"])
    repo = Repo(tmp_path / "repo", old=old)
    repo.change(entry())
    repo.check(success=True)


def test_modified_legacy_record_requires_safe_current_scope(tmp_path):
    old = entry("OLD", ["src/base.py", "../../report.md (outside repository)"])
    repo = Repo(tmp_path / "repo", old=old)
    repo.change(data=document([{**repo.old, "task": "Changed synthetic record"}, entry()]))
    repo.check(success=False)


def test_invalid_base_does_not_fall_back_to_another_comparison(repo):
    repo.change(entry())
    repo.check(success=False, base="does-not-exist")


def test_unrelated_histories_cannot_be_treated_as_zero_changes(repo):
    repo.git("checkout", "-q", "--orphan", "disconnected")
    repo.write("README.md", "Synthetic disconnected history\n")
    repo.commit("Synthetic orphan")
    repo.check(success=False)


def test_non_git_snapshot_cannot_claim_a_verified_comparison(tmp_path):
    path = tmp_path / "snapshot"
    (path / "scripts").mkdir(parents=True)
    (path / "docs").mkdir()
    shutil.copy2(CHECKER, path / "scripts/check_ai_use_log.py")
    (path / LOG).write_text(yaml.safe_dump(document([entry()])))
    result = subprocess.run([sys.executable, str(path / "scripts/check_ai_use_log.py"),
                             "--base", "HEAD^"], capture_output=True, text=True, check=False)
    assert result.returncode == 1
    assert "Traceback" not in result.stderr


@pytest.mark.parametrize("path", ["src/分析.py", "src/line\nbreak.py"])
def test_git_quoted_names_cannot_hide_a_source_change(repo, path):
    repo.change(files={path: "VALUE = 2\n"})
    repo.check(success=False)


def test_unicode_source_with_exact_audit_coverage_passes(repo):
    repo.change(entry(paths=["src/分析.py"]), files={"src/分析.py": "VALUE = 2\n"})
    repo.check(success=True)


def test_rename_out_of_source_is_still_a_triggering_deletion(repo):
    repo.git("mv", "src/base.py", "docs/moved.txt")
    repo.commit("Synthetic source relocation")
    repo.check(success=False)


def test_rename_can_be_covered_by_old_and_new_repository_paths(repo):
    repo.git("mv", "src/base.py", "docs/moved.txt")
    repo.write_log(document([repo.old, entry(paths=["src/base.py", "docs/moved.txt"])]))
    repo.commit("Synthetic audited relocation")
    repo.check(success=True)


def test_deleting_the_log_cannot_disable_the_gate(repo):
    (repo.root / LOG).unlink()
    repo.change()
    repo.check(success=False)


def test_uncommitted_log_edits_are_not_commit_evidence(repo):
    repo.change()
    repo.write_log(document([repo.old, entry()]))
    repo.check(success=False)


@pytest.mark.parametrize("field", ["model", "session"])
def test_missing_metadata_without_reason_and_proof_fails(repo, field):
    repo.change(entry(**{field: None}))
    repo.check(success=False)


@pytest.mark.parametrize("missing", [None, {}, {"agent": "Unknown"}, {"session": ""}, "session"])
def test_missing_metadata_declaration_must_be_precise(repo, missing):
    repo.change(entry(session=None, missing_metadata=missing))
    repo.check(success=False)


def test_imported_record_with_preserved_original_passes(repo):
    original = entry(agent="Synthetic imported tool", model=None, session=None)
    current, path, raw = proof(original)
    install_proof(repo, current, path, raw)
    repo.check(success=True)


def test_imported_placeholder_is_preserved_without_inventing_a_model(repo):
    original = entry(model="Exact identifier unavailable in the synthetic import", session=None)
    current, path, raw = proof(original)
    current["missing_metadata"]["model"] = "Original metadata only retained a limitation statement"
    install_proof(repo, current, path, raw)
    repo.check(success=True)


def test_imported_record_cannot_change_original_values(repo):
    current, path, raw = proof(entry(model=None, session=None))
    current["task"] = "Rewritten history"
    install_proof(repo, current, path, raw)
    repo.check(success=False)


def test_imported_proof_cannot_name_a_different_record(repo):
    current, path, raw = proof(entry(model=None, session=None))
    current["provenance"]["record_id"] = "OTHER"
    install_proof(repo, current, path, raw)
    repo.check(success=False)


def test_imported_evidence_requires_unique_records(repo):
    original = entry(model=None, session=None)
    current, path, raw = proof(original, content={"schema_version": "1.0", "records": [original, original]})
    install_proof(repo, current, path, raw)
    repo.check(success=False)


def test_workspace_reference_is_not_a_provider_session_claim(repo):
    current, path, raw = proof(entry(), kind="workspace")
    install_proof(repo, current, path, raw)
    repo.check(success=True)


@pytest.mark.parametrize("field,value", [
    ("reference", "workspace:different"), ("session_kind", "provider"),
    ("model_exposure", "available"), ("schema_version", "2.0"),
])
def test_workspace_evidence_must_match_its_explicit_limits(repo, field, value):
    content = {"schema_version": "1.0", "reference": REF,
               "session_kind": "workspace", "model_exposure": "unavailable", field: value}
    current, path, raw = proof(entry(), kind="workspace", content=content)
    install_proof(repo, current, path, raw)
    repo.check(success=False)


@pytest.mark.parametrize("field,value", [
    ("session", "provider-looking-but-not-evidence"), ("session_kind", "provider"),
    ("model", "invented model"),
])
def test_workspace_record_cannot_relabel_missing_provider_metadata(repo, field, value):
    current, path, raw = proof(entry(), kind="workspace")
    current[field] = value
    install_proof(repo, current, path, raw)
    repo.check(success=False)


def test_workspace_marker_without_provenance_fails(repo):
    repo.change(entry(session_kind="workspace", session=REF))
    repo.check(success=False)


@pytest.mark.parametrize("path", ["../outside.json", "/tmp/outside.json", "src/proof.json",
                                  "docs/../proof.json", "docs\\proof.json"])
def test_provenance_cannot_read_unsafe_or_non_docs_paths(repo, path):
    current, safe, raw = proof(entry(), kind="workspace")
    current["provenance"]["evidence_file"] = path
    install_proof(repo, current, safe, raw)
    repo.check(success=False)


def test_wrong_evidence_digest_fails(repo):
    current, path, raw = proof(entry(), kind="workspace")
    current["provenance"]["evidence_sha256"] = "0" * 64
    install_proof(repo, current, path, raw)
    repo.check(success=False)


def test_uncommitted_evidence_cannot_replace_the_committed_file(repo):
    current, path, raw = proof(entry(), kind="workspace")
    install_proof(repo, current, path, raw)
    repo.write(path, raw + b"\n")
    repo.check(success=False)


def test_symlink_evidence_is_not_followed(repo, tmp_path):
    current, path, raw = proof(entry(), kind="workspace")
    outside = tmp_path / "outside.json"
    outside.write_bytes(raw)
    target = repo.root / path
    target.parent.mkdir(parents=True)
    target.symlink_to(outside)
    repo.change(current)
    repo.check(success=False)


def test_symlink_parent_is_not_followed(repo):
    current, path, raw = proof(entry(), kind="workspace")
    actual = repo.root / "actual-evidence"
    actual.mkdir()
    (actual / "synthetic-evidence.json").write_bytes(raw)
    (repo.root / "docs/code-governance").symlink_to(actual, target_is_directory=True)
    repo.change(current)
    repo.check(success=False)


@pytest.mark.parametrize("raw", [
    b'{"schema_version":"1.0","schema_version":"1.0","reference":"workspace:synthetic-fixture/audit","session_kind":"workspace","model_exposure":"unavailable"}',
    b'{"schema_version":"1.0","reference":"workspace:synthetic-fixture/audit","session_kind":"workspace","model_exposure":"unavailable","extra":NaN}',
    b'[]', b'not json',
])
def test_ambiguous_or_nonfinite_evidence_json_fails(repo, raw):
    current, path, _ = proof(entry(), kind="workspace")
    current["provenance"]["evidence_sha256"] = hashlib.sha256(raw).hexdigest()
    install_proof(repo, current, path, raw)
    repo.check(success=False)


def test_unknown_provenance_kind_fails(repo):
    current, path, raw = proof(entry(), kind="workspace")
    current["provenance"]["kind"] = "unverified-waiver"
    install_proof(repo, current, path, raw)
    repo.check(success=False)


@pytest.mark.parametrize("field", ["model", "session"])
@pytest.mark.parametrize("value", [42, False, [], {}, ""])
def test_imported_missing_metadata_cannot_hide_malformed_values(repo, field, value):
    original = entry(model=None, session=None)
    original[field] = value
    current, path, raw = proof(original)
    current["missing_metadata"][field] = "Synthetic malformed source is not valid metadata"
    install_proof(repo, current, path, raw)
    repo.check(success=False)


@pytest.mark.parametrize("kind", ["other", "", None, [], {}])
def test_unknown_session_kind_fails_cleanly(repo, kind):
    repo.change(entry(session_kind=kind))
    repo.check(success=False)


@pytest.mark.parametrize("kind", [None, "provider"])
def test_workspace_prefix_cannot_avoid_explicit_workspace_provenance(repo, kind):
    current = entry(session=REF)
    if kind is not None:
        current["session_kind"] = kind
    repo.change(current)
    repo.check(success=False)


def test_previous_record_cannot_be_removed_to_hide_history(repo):
    repo.change(data=document([entry()]))
    repo.check(success=False)


def test_agents_backup_is_not_the_actual_entry_point(repo):
    repo.change(files={"AGENTS.md.backup": "Synthetic backup text\n"})
    repo.check(success=True)


def test_actual_agents_entry_point_requires_a_log_update(repo):
    repo.change(files={"AGENTS.md": "Synthetic entry point change\n"})
    repo.check(success=False)


def test_committed_symlink_evidence_is_rejected_even_with_regular_working_file(repo):
    current, path, raw = proof(entry(), kind="workspace")
    target = repo.root / path
    target.parent.mkdir(parents=True)
    target.symlink_to(raw.decode())
    repo.change(current)
    target.unlink()
    target.write_bytes(raw)
    repo.check(success=False)


def test_committed_symlink_log_is_rejected_even_with_regular_working_file(repo):
    raw = yaml.safe_dump(document([repo.old, entry()]), sort_keys=False).encode()
    target = repo.root / LOG
    target.unlink()
    target.symlink_to(raw.decode())
    repo.write("src/work.py", "VALUE = 2\n")
    repo.commit("Synthetic committed log link")
    target.unlink()
    target.write_bytes(raw)
    repo.check(success=False)


@pytest.mark.parametrize("reference", ["workspace:", "workspace:   "])
def test_workspace_reference_requires_an_actual_context_identifier(repo, reference):
    content = {"schema_version": "1.0", "reference": reference,
               "session_kind": "workspace", "model_exposure": "unavailable"}
    current, path, raw = proof(entry(), kind="workspace", content=content)
    current["session"] = reference
    current["provenance"]["reference"] = reference
    install_proof(repo, current, path, raw)
    repo.check(success=False)


@pytest.mark.parametrize("exponent", [b"1e999", b"-1e999"])
def test_overflowed_json_numbers_cannot_bypass_nonfinite_evidence_checks(repo, exponent):
    content = {"schema_version": "1.0", "reference": REF, "session_kind": "workspace",
               "model_exposure": "unavailable", "extra": 1}
    current, path, raw = proof(entry(), kind="workspace", content=content)
    assert raw.count(b'"extra": 1') == 1
    raw = raw.replace(b'"extra": 1', b'"extra": ' + exponent)
    current["provenance"]["evidence_sha256"] = hashlib.sha256(raw).hexdigest()
    install_proof(repo, current, path, raw)
    repo.check(success=False)


def test_finite_json_numbers_remain_valid_evidence(repo):
    content = {"schema_version": "1.0", "reference": REF, "session_kind": "workspace",
               "model_exposure": "unavailable", "extra": 1.25}
    current, path, raw = proof(entry(), kind="workspace", content=content)
    install_proof(repo, current, path, raw)
    repo.check(success=True)
