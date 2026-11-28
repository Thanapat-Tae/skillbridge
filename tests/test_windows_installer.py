"""Windows entry-point guards; never touch an existing real environment."""

import os
from pathlib import Path
import shutil
import subprocess

import pytest


pytestmark = pytest.mark.skipif(os.name != "nt", reason="Windows CMD scripts")
REPO = Path(__file__).resolve().parents[1]


def run_script(tmp_path, name, env=None, timeout=30):
    shutil.copyfile(REPO / name, tmp_path / name)
    return subprocess.run(
        [os.environ["COMSPEC"], "/d", "/c", name],
        cwd=tmp_path,
        env=env,
        capture_output=True,
        encoding="utf-8",
        errors="replace",
        timeout=timeout,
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


@pytest.mark.parametrize("profile_kind", ["normal", "missing", "unicode"])
def test_fresh_install_ignores_destination_overrides_and_launcher_propagates_status(tmp_path, profile_kind):
    if shutil.which("uv.exe") is None:
        pytest.skip("uv is required for the real Windows installer integration test")

    checkout = tmp_path / "checkout with spaces"
    checkout.mkdir()
    for name in ("pyproject.toml", "README.md", "LICENSE"):
        shutil.copyfile(REPO / name, checkout / name)
    shutil.copytree(REPO / "src", checkout / "src",
                    ignore=shutil.ignore_patterns("__pycache__"))

    outside = tmp_path / "outside"
    outside.mkdir()
    marker = outside / "keep.txt"
    marker.write_text("unchanged", encoding="utf-8")
    config = '[pip]\ntarget = "' + outside.as_posix() + '"\n'
    (checkout / "uv.toml").write_text(config, encoding="utf-8")
    explicit_config = tmp_path / "uv.toml"
    explicit_config.write_text(config, encoding="utf-8")

    profile = tmp_path / ("profile_\u0e44\u0e17\u0e22" if profile_kind == "unicode" else "profile")
    (profile / ".agents" / "skills").mkdir(parents=True)
    (profile / ".claude").mkdir()
    (profile / ".claude" / "skills").write_text("not a directory", encoding="utf-8")
    (profile / ".codex" / "skills").mkdir(parents=True)
    env = dict(os.environ)
    env.update({
        "USERPROFILE": str(profile),
        "UV_CONFIG_FILE": str(explicit_config),
        "UV_WORKING_DIR": str(outside),
        "UV_TARGET": str(outside),
        "UV_PREFIX": str(outside),
        "UV_PIP_TARGET": str(outside),
        "UV_PIP_PREFIX": str(outside),
        "UV_SYSTEM_PYTHON": "true",
    })
    if profile_kind == "missing":
        env.pop("USERPROFILE", None)
    result = run_script(checkout, "install.cmd", env, timeout=180)
    assert result.returncode == 0, result.stdout + result.stderr
    assert "Installed SkillBridge" in result.stdout
    assert "Installation complete." in result.stdout
    if profile_kind == "missing":
        assert "USERPROFILE is not set" in result.stdout
        assert str(profile / ".agents" / "skills") not in result.stdout
    else:
        assert str(profile / ".agents" / "skills") in result.stdout
        assert str(profile / ".codex" / "skills") in result.stdout
    assert str(profile / ".claude" / "skills") not in result.stdout
    assert list(outside.iterdir()) == [marker]
    assert marker.read_text(encoding="utf-8") == "unchanged"

    # The caller's environment must not affect the returned startup status.
    env.pop("SKILLBRIDGE_ROOTS", None)
    env["ERRORLEVEL"] = "0"
    result = run_script(checkout, "start-skillbridge.cmd", env)
    assert result.returncode == 2, result.stdout + result.stderr
    assert "Set SKILLBRIDGE_ROOTS" in result.stderr
