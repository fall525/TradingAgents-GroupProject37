"""English submission covers preserve identity and avoid unintended documents."""

import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

SOURCE = Path(__file__).resolve().parents[2] / "tools/set_stage03_owner.py"


def cover_fixture(tmp_path):
    script = tmp_path / "tools/set_stage03_owner.py"
    script.parent.mkdir()
    shutil.copy2(SOURCE, script)
    folder = tmp_path / "docs/stage03"
    governance = folder / "governance"
    governance.mkdir(parents=True)
    manifest = governance / "file-manifest.json"
    manifest.write_text(json.dumps({"scope": "Stage3", "files": ["docs/other.md"]}))
    return script, folder, manifest


def test_cover_writes_only_the_requested_english_identity(tmp_path):
    script, folder, manifest = cover_fixture(tmp_path)
    result = subprocess.run(
        [sys.executable, str(script), "--name", "CUN Zhuohong", "--student-id", "60580313"],
        capture_output=True, text=True, check=False,
    )
    assert result.returncode == 0, result.stderr
    text = (folder / "Stage03_Author_EN.md").read_text()
    assert "Student name: CUN Zhuohong" in text
    assert "Student ID: 60580313" in text
    assert not (folder / "Stage03_Author_ZH.md").exists()
    assert json.loads(manifest.read_text()) == {
        "scope": "Stage3",
        "files": ["docs/other.md", "docs/stage03/Stage03_Author_EN.md"],
    }


@pytest.mark.parametrize("name,student_id", [
    ("", "60580313"),
    ("Your Name", "60580313"),
    ("CUN Zhuohong", "Your Student ID"),
    ("CUN\nZhuohong", "60580313"),
    ("CUN Zhuohong", "6058\t0313"),
])
def test_invalid_identity_stops_before_writing_a_cover(tmp_path, name, student_id):
    script, folder, manifest = cover_fixture(tmp_path)
    before = manifest.read_bytes()
    result = subprocess.run(
        [sys.executable, str(script), "--name", name, "--student-id", student_id],
        capture_output=True, text=True, check=False,
    )
    assert result.returncode != 0
    assert list(folder.glob("Stage03_Author_*.md")) == []
    assert manifest.read_bytes() == before
