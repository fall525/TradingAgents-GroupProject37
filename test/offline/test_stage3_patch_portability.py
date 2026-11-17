"""UTF-8, binary payload and clean-branch contracts for the patch installer."""

from __future__ import annotations

import importlib.util
import io
import os
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SPEC = importlib.util.spec_from_file_location("stage3_portable_installer", ROOT / "tools/apply_stage03.py")
INSTALLER = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(INSTALLER)

BASE_CONFIG = '''# Shared configuration shared by the installation fixture.
_ENV_OVERRIDES = {
    "TRADINGAGENTS_LLM_MAX_RETRIES": "llm_max_retries",
}

def build_default_config():
    return _apply_env_overrides({
        "llm_max_retries": None,
    })
'''

DESIRED_CONFIG = BASE_CONFIG.replace(
    '    "TRADINGAGENTS_LLM_MAX_RETRIES": "llm_max_retries",',
    '    "TRADINGAGENTS_LLM_MAX_RETRIES": "llm_max_retries",\n'
    '    "TRADINGAGENTS_STAGE3_VOTING_ENABLED": "stage3_voting_enabled",\n'
    '    "TRADINGAGENTS_STAGE3_EVIDENCE_POLICY": "stage3_evidence_policy",',
).replace(
    '        "llm_max_retries": None,',
    '        "llm_max_retries": None,\n'
    '        "stage3_voting_enabled": False,\n'
    '        "stage3_vote_weights": None,\n'
    '        "stage3_evidence_policy": "compatible",',
)


def raw_git(repo, *args, input_bytes=None):
    result = subprocess.run(["git", *args], cwd=repo, input=input_bytes,
                            capture_output=True, check=False)
    assert result.returncode == 0, result.stderr.decode("utf-8", errors="replace")
    return result.stdout


def commit(repo, message):
    raw_git(repo, "add", "--all")
    raw_git(repo, "-c", "user.name=Stage3 fixture", "-c", "user.email=fixture@example.invalid",
            "-c", "commit.gpgsign=false", "commit", "-qm", message)


def tree(repo):
    return {p.relative_to(repo).as_posix(): p.read_bytes()
            for p in repo.rglob("*") if p.is_file() and ".git" not in p.relative_to(repo).parts}


def write(repo, relative, value):
    target = repo / relative
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(value if isinstance(value, bytes) else value.encode("utf-8"))


def binary_document():
    target = io.BytesIO()
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("word/document.xml", "<document>风险检查与交易说明</document>")
    return target.getvalue()


def fixture(tmp_path, *, shared_config=False):
    builder = tmp_path / "构建目录"
    repo = tmp_path / "工作 目录"
    package = tmp_path / "交付目录"
    builder.mkdir()
    package.mkdir()
    write(builder, ".gitattributes", "* text=auto eol=lf\n*.docx binary\n")
    write(builder, INSTALLER.CONFIG_PATH, BASE_CONFIG)
    write(builder, "notes.md", "原始报告\n")
    write(builder, "untouched.txt", "Preserve this independent file\n")
    raw_git(builder, "init", "-q", "-b", "stage3/portability")
    commit(builder, "Private baseline fixture")
    shutil.copytree(builder, repo)
    write(builder, INSTALLER.CONFIG_PATH, DESIRED_CONFIG)
    write(builder, "notes.md", "风险复核说明\n")
    write(builder, "docs/guide.md", "交易提案与风险分析\n保持原始证据\n")
    document = binary_document()
    write(builder, "docs/spec.docx", document)
    raw_git(builder, "add", "--all")
    patch = raw_git(builder, "diff", "--cached", "--binary", "--full-index")
    write(package, "stage03.patch", patch)
    write(package, "repo_overlay/" + INSTALLER.CONFIG_PATH, DESIRED_CONFIG)
    if shared_config:
        config = BASE_CONFIG.replace(
            '    "TRADINGAGENTS_LLM_MAX_RETRIES": "llm_max_retries",',
            '    "TRADINGAGENTS_LLM_MAX_RETRIES": "llm_max_retries",\n'
            '    "TRADINGAGENTS_LLM_TIMEOUT_SECONDS": "llm_timeout_seconds",',
        ).replace('        "llm_max_retries": None,',
                  '        "llm_max_retries": None,\n'
                  '        "llm_timeout_seconds": None,')
        write(repo, INSTALLER.CONFIG_PATH, config)
        commit(repo, "Independent shared configuration")
    return repo, package, patch, document


@pytest.mark.parametrize("shared_config", [False, True])
def test_real_git_preserves_chinese_text_binary_document_and_independent_config(tmp_path, shared_config):
    repo, package, _, document = fixture(tmp_path, shared_config=shared_config)
    before = tree(repo)
    checked = INSTALLER.run(repo, package)
    assert checked["status"] == "check_passed"
    assert checked["shared_config_merge"] is shared_config
    assert tree(repo) == before
    applied = INSTALLER.run(repo, package, apply=True)
    assert applied["status"] == "applied" and applied["remote_operations"] == []
    assert (repo / "notes.md").read_bytes() == "风险复核说明\n".encode()
    assert (repo / "docs/guide.md").read_bytes() == "交易提案与风险分析\n保持原始证据\n".encode()
    assert (repo / "docs/spec.docx").read_bytes() == document
    assert (repo / "untouched.txt").read_bytes() == before["untouched.txt"]
    current = (repo / INSTALLER.CONFIG_PATH).read_text(encoding="utf-8")
    if shared_config:
        assert '"llm_timeout_seconds": None,' in current
        assert '"TRADINGAGENTS_LLM_TIMEOUT_SECONDS": "llm_timeout_seconds",' in current
    else:
        assert current == DESIRED_CONFIG
    assert "stage3_evidence_policy" in current


def test_windows_text_pipe_conversion_cannot_change_the_patch_bytes(tmp_path, monkeypatch):
    repo, package, patch, document = fixture(tmp_path)
    real_run = subprocess.run
    received = []

    def simulate_windows_text_pipe(*args, **kwargs):
        data = kwargs.get("input")
        if data is not None:
            # Text-mode Windows pipes translate LF even with UTF-8 encoding.
            if isinstance(data, str):
                data = data.replace("\n", "\r\n").encode("utf-8")
            received.append(data)
            kwargs["input"] = data
        text_mode = kwargs.pop("text", False)
        encoding = kwargs.pop("encoding", None)
        was_text = text_mode or encoding is not None
        kwargs.pop("errors", None)
        result = real_run(*args, **kwargs)
        if was_text:
            return subprocess.CompletedProcess(result.args, result.returncode,
                                               result.stdout.decode("utf-8"),
                                               result.stderr.decode("utf-8", errors="replace"))
        return result

    monkeypatch.setattr(INSTALLER.subprocess, "run", simulate_windows_text_pipe)
    assert INSTALLER.run(repo, package, apply=True)["status"] == "applied"
    assert received == [patch]
    assert (repo / "docs/spec.docx").read_bytes() == document


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX ASCII locale probe complements Windows pipe simulation")
def test_cli_reads_utf8_patch_when_python_utf8_mode_and_locale_coercion_are_disabled(tmp_path):
    repo, package, _, document = fixture(tmp_path)
    # Use ASCII argument paths so the subprocess probes file decoding, not POSIX argv decoding.
    ascii_repo = tmp_path / "repo"
    ascii_package = tmp_path / "package"
    repo.rename(ascii_repo)
    package.rename(ascii_package)
    env = dict(os.environ, LC_ALL="C", PYTHONCOERCECLOCALE="0", PYTHONUTF8="0")
    result = subprocess.run([
        sys.executable, str(ROOT / "tools/apply_stage03.py"),
        "--repo", str(ascii_repo), "--package", str(ascii_package), "--apply",
    ], env=env, capture_output=True, check=False)
    assert result.returncode == 0, result.stderr.decode("utf-8", errors="replace")
    assert b'"status": "applied"' in result.stdout
    assert (ascii_repo / "docs/spec.docx").read_bytes() == document
    assert (ascii_repo / "docs/guide.md").read_bytes() == "交易提案与风险分析\n保持原始证据\n".encode()


@pytest.mark.parametrize("branch", ["main", "master", "develop", "detached"])
def test_protected_or_detached_branch_refuses_application_without_writes(tmp_path, branch):
    repo, package, _, _ = fixture(tmp_path)
    if branch == "detached":
        raw_git(repo, "checkout", "--detach", "-q")
    else:
        raw_git(repo, "switch", "-c", branch)
    before = tree(repo)
    with pytest.raises(ValueError, match="personal feature branch"):
        INSTALLER.run(repo, package, apply=True)
    assert tree(repo) == before


def test_dirty_tree_refuses_application_without_writes(tmp_path):
    repo, package, _, _ = fixture(tmp_path)
    write(repo, "untouched.txt", "Keep the contributor's unfinished work\n")
    before = tree(repo)
    with pytest.raises(ValueError, match="not clean"):
        INSTALLER.run(repo, package, apply=True)
    assert tree(repo) == before


def test_already_committed_installation_is_not_applied_again(tmp_path):
    repo, package, _, _ = fixture(tmp_path)
    INSTALLER.run(repo, package, apply=True)
    commit(repo, "Applied module fixture")
    before = tree(repo)
    with pytest.raises(ValueError, match="No supplied baseline matches"):
        INSTALLER.run(repo, package, apply=True)
    assert tree(repo) == before


def test_subdirectory_is_not_mistaken_for_repository_root(tmp_path):
    repo, package, _, _ = fixture(tmp_path)
    before = tree(repo)
    with pytest.raises(ValueError, match="working-tree root"):
        INSTALLER.run(repo / "src", package, apply=True)
    assert tree(repo) == before
