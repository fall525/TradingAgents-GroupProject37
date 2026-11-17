"""S3-SHARED-1: preserve independent configuration while applying the Stage 3 increment."""

import ast
import difflib
import importlib.util
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SPEC = importlib.util.spec_from_file_location("stage3_patch_tool", ROOT / "tools/apply_stage03.py")
patch_tool = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(patch_tool)
DESIRED = (ROOT / patch_tool.CONFIG_PATH).read_text()

BASE = '''_ENV_OVERRIDES = {
    "TRADINGAGENTS_LLM_MAX_RETRIES": "llm_max_retries",
}

def build_default_config():
    return _apply_env_overrides({
        "llm_max_retries": None,
    })
'''


def with_external_config(source):
    return source.replace(
        '    "TRADINGAGENTS_LLM_MAX_RETRIES": "llm_max_retries",',
        '    "TRADINGAGENTS_LLM_MAX_RETRIES": "llm_max_retries",\n'
        '    "TRADINGAGENTS_LLM_TIMEOUT_SECONDS": "llm_timeout_seconds",\n'
        '    "TRADINGAGENTS_APP_RETRY_MAX_ATTEMPTS": "app_retry_max_attempts",',
    ).replace('        "llm_max_retries": None,',
              '        "llm_max_retries": None,\n'
              '        "llm_timeout_seconds": None,\n'
              '        "app_retry_max_attempts": 0,')


def values(source, name):
    return {key: ast.literal_eval(value)
            for key, value in patch_tool._config_dicts(source)[name][1].items()}


def test_merge_preserves_external_keys_and_adds_only_owned_entries():
    current = with_external_config(BASE)
    merged = patch_tool.merge_shared_config(current, DESIRED)
    before, after = values(current, "defaults"), values(merged, "defaults")
    assert {key: after[key] for key in before} == before
    assert set(after) - set(before) == set(patch_tool.CONFIG_KEYS)
    assert after["stage3_voting_enabled"] is False
    assert after["stage3_evidence_policy"] == "compatible"
    assert after["llm_timeout_seconds"] is None
    assert after["app_retry_max_attempts"] == 0
    assert values(merged, "env")["TRADINGAGENTS_LLM_TIMEOUT_SECONDS"] == "llm_timeout_seconds"
    assert patch_tool.merge_shared_config(merged, DESIRED) == merged


def test_merge_does_not_execute_imports_or_top_level_code():
    current = with_external_config(BASE) + '\nraise RuntimeError("must never execute configuration")\n'
    assert 'raise RuntimeError("must never execute configuration")' in patch_tool.merge_shared_config(
        current, DESIRED)


@pytest.mark.parametrize("current", [
    BASE.replace('"llm_max_retries": None,', '"llm_max_retries": None'),
    BASE.replace('"llm_max_retries": None,', '"llm_max_retries": None, # retained comment'),
])
def test_merge_accepts_a_final_entry_without_comma_or_with_comment(current):
    merged = patch_tool.merge_shared_config(current, DESIRED)
    assert values(merged, "defaults")["stage3_evidence_policy"] == "compatible"


@pytest.mark.parametrize("current", [
    BASE.replace('"llm_max_retries": None,', '"stage3_voting_enabled": True,'),
    BASE.replace('"llm_max_retries": None,', '"stage3_evidence_policy": "strict",'),
    BASE.replace('"llm_max_retries": None,', '"stage3_voting_enabled": 0,'),
    BASE.replace('"llm_max_retries": None,', '**other_config,'),
    BASE.replace('"llm_max_retries": None,', '"x": None, "x": None,'),
    BASE.replace('return _apply_env_overrides({', 'return other_builder({'),
    BASE + '\ninvalid syntax [',
])
def test_unrecognized_or_conflicting_config_is_rejected(current):
    with pytest.raises(ValueError):
        patch_tool.merge_shared_config(current, DESIRED)


def git(repo, *args):
    return subprocess.run(["git", *args], cwd=repo, check=True, capture_output=True, text=True)


def private_repo(tmp_path, *, conflicting=False, nonconfig_change=False):
    repo, package = tmp_path / "repo", tmp_path / "package"
    repo.mkdir()
    target = repo / patch_tool.CONFIG_PATH
    target.parent.mkdir(parents=True)
    current = with_external_config(BASE)
    if conflicting:
        current = current.replace('"llm_max_retries": None,', '"stage3_voting_enabled": True,')
    target.write_text(current)
    other = repo / "stage3-boundary.txt"
    other.write_text("unrelated change\n" if nonconfig_change else "before\n")
    # An unrelated file must survive an atomic patch application.
    (repo / "external-component.txt").write_text("preserve unrelated component\n")
    git(repo, "init", "-q", "-b", "stage3/test")
    git(repo, "add", ".")
    git(repo, "-c", "user.name=Stage3 fixture", "-c", "user.email=fixture@example.invalid",
        "commit", "-qm", "Private contract fixture")
    desired = patch_tool.merge_shared_config(BASE, DESIRED)
    config_diff = "".join(difflib.unified_diff(
        BASE.splitlines(keepends=True), desired.splitlines(keepends=True),
        fromfile=f"a/{patch_tool.CONFIG_PATH}", tofile=f"b/{patch_tool.CONFIG_PATH}"))
    patch = (f"diff --git a/{patch_tool.CONFIG_PATH} b/{patch_tool.CONFIG_PATH}\n" + config_diff
             + "diff --git a/stage3-boundary.txt b/stage3-boundary.txt\n"
             + "--- a/stage3-boundary.txt\n+++ b/stage3-boundary.txt\n@@ -1 +1 @@\n-before\n+after\n")
    package.mkdir()
    (package / "stage03.patch").write_text(patch)
    desired_path = package / "repo_overlay" / patch_tool.CONFIG_PATH
    desired_path.parent.mkdir(parents=True)
    desired_path.write_text(DESIRED)
    return repo, package


def tree(repo):
    return {p.relative_to(repo): p.read_bytes() for p in repo.rglob("*")
            if p.is_file() and ".git" not in p.parts}


def test_selector_checks_then_atomically_applies_with_external_config_configuration(tmp_path):
    repo, package = private_repo(tmp_path)
    before = tree(repo)
    check = patch_tool.run(repo, package)
    assert check["shared_config_merge"] is True
    assert tree(repo) == before
    result = patch_tool.run(repo, package, apply=True)
    assert result["status"] == "applied"
    assert result["remote_operations"] == []
    assert (repo / "stage3-boundary.txt").read_text() == "after\n"
    assert (repo / "external-component.txt").read_bytes() == before[Path("external-component.txt")]
    assert values((repo / patch_tool.CONFIG_PATH).read_text(), "defaults")["app_retry_max_attempts"] == 0


@pytest.mark.parametrize("options", [{"conflicting": True}, {"nonconfig_change": True}])
def test_selector_rejects_shared_or_other_conflicts_without_partial_writes(tmp_path, options):
    repo, package = private_repo(tmp_path, **options)
    before = tree(repo)
    with pytest.raises(ValueError):
        patch_tool.run(repo, package, apply=True)
    assert tree(repo) == before


def test_patch_without_config_is_not_mistaken_for_a_config_only_conflict():
    patch = "diff --git a/other.py b/other.py\n--- a/other.py\n+++ b/other.py\n"
    assert patch_tool._without_config(patch) == patch
