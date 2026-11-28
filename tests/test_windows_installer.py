"""Windows entry-point guards; never touch an existing real environment."""

import os
from pathlib import Path
import shutil
import subprocess

import pytest


pytestmark = pytest.mark.skipif(os.name != "nt", reason="Windows CMD scripts")
REPO = Path(__file__).resolve().parents[1]


def run_script(tmp_path, name, env=None):
    shutil.copyfile(REPO / name, tmp_path / name)
    return subprocess.run(
        [os.environ["COMSPEC"], "/d", "/c", name],
        cwd=tmp_path,
        env=env,
        capture_output=True,
        text=True,
        timeout=30,
    )


def test_installer_preserves_existing_environment(tmp_path):
    existing = tmp_path / ".venv"
    existing.mkdir()
    marker = existing / "keep.txt"
    marker.write_text("unchanged", encoding="utf-8")
    result = run_script(tmp_path, "install.cmd")
    assert result.returncode != 0
    assert "Refusing to modify it" in result.stderr
    assert marker.read_text(encoding="utf-8") == "unchanged"
    assert list(existing.iterdir()) == [marker]


def test_installer_reports_missing_uv(tmp_path):
    env = dict(os.environ)
    env["PATH"] = str(Path(os.environ["SystemRoot"]) / "System32")
    result = run_script(tmp_path, "install.cmd", env)
    assert result.returncode != 0
    assert "uv.exe not found" in result.stderr
    assert not (tmp_path / ".venv").exists()


def test_launcher_reports_missing_environment(tmp_path):
    result = run_script(tmp_path, "start-skillbridge.cmd")
    assert result.returncode != 0
    assert "Run install.cmd first" in result.stderr
    assert not result.stdout.strip()
