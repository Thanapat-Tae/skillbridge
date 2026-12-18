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


@pytest.mark.parametrize("script", ["start-skillbridge.cmd", "check-install.cmd"])
def test_launcher_reports_missing_environment(tmp_path, script):
    result = run_script(tmp_path, script)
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

    if profile_kind == "normal":
        # The check must exercise the installed server via the real launcher,
        # even with a broken inherited root and a checkout path with spaces.
        tests = checkout / "tests"
        tests.mkdir()
        shutil.copyfile(REPO / "tests/check_install.py", tests / "check_install.py")
        env.update(SKILLBRIDGE_ROOTS=str(outside / "missing-private-root"),
                   PYTHONPATH=str(outside), CONTROL_PLANE_API_KEY="fake-do-not-print")
        (outside / "skillbridge.py").write_text("raise RuntimeError('shadow')", encoding="utf-8")
        result = run_script(checkout, "check-install.cmd", env, timeout=90)
        assert result.returncode == 0, result.stdout + result.stderr
        assert "5 read-only tools passed" in result.stdout
        for private in ("missing-private-root", "fake-do-not-print", str(outside)):
            assert private not in result.stdout + result.stderr

        # Prove that the CMD check actually exercises the launcher and
        # propagates a startup failure without forwarding its stderr.
        (checkout / "start-skillbridge.cmd").write_text(
            "@echo off\necho private-launcher-detail 1>&2\nexit /b 2\n", encoding="ascii"
        )
        result = run_script(checkout, "check-install.cmd", env, timeout=90)
        assert result.returncode != 0
        assert "Local check failed" in result.stderr
        assert "private-launcher-detail" not in result.stdout + result.stderr
        assert "tools passed" not in result.stdout

        # A stale environment must fail without changing the installed package.
        (checkout / "pyproject.toml").write_text('[project]\nversion = "0.0.0"\n')
        result = run_script(checkout, "check-install.cmd", env)
        assert result.returncode != 0
        assert "version" in result.stderr
        assert "tools passed" not in result.stdout
        assert marker.read_text(encoding="utf-8") == "unchanged"


def test_local_upgrade_verifies_both_sides_and_restores_launcher(tmp_path):
    """A synthetic older version exercises the switch without fetching history."""
    import json
    import tomllib

    if shutil.which("uv.exe") is None:
        pytest.skip("uv is required for the Windows upgrade test")
    checkout = tmp_path / "upgrade test"
    checkout.mkdir()
    for name in ("pyproject.toml", "README.md", "LICENSE", "windows_runtime.py",
                 "start-skillbridge.cmd", "check-install.cmd"):
        shutil.copyfile(REPO / name, checkout / name)
    shutil.copytree(REPO / "src", checkout / "src",
                    ignore=shutil.ignore_patterns("__pycache__"))
    (checkout / "tests").mkdir()
    shutil.copyfile(REPO / "tests/check_install.py", checkout / "tests/check_install.py")
    project = checkout / "pyproject.toml"
    target = tomllib.loads(project.read_text(encoding="utf-8"))["project"]["version"]
    sources = {p: p.read_bytes() for p in (project, checkout / "src/skillbridge/__init__.py")}
    for path, data in sources.items():
        path.write_bytes(data.replace(target.encode(), b"0.5.99"))
    result = run_script(checkout, "install.cmd", timeout=180)
    assert result.returncode == 0, result.stdout + result.stderr
    for path, data in sources.items():
        path.write_bytes(data)

    state = checkout / ".venv/skillbridge-runtimes/active.json"
    config = checkout / "config.local.toml"
    config.write_bytes(b"untouched")
    outside = tmp_path / "outside"
    outside.mkdir()
    env = dict(os.environ, SKILLBRIDGE_ROOTS=str(outside), UV_TARGET=str(outside),
               UV_PROJECT=str(outside), CONTROL_PLANE_API_KEY="dummy-secret", ERRORLEVEL="0")

    def run(name, success):
        result = run_script(checkout, name, env, timeout=240)
        assert (result.returncode == 0) == success, result.stdout + result.stderr
        assert "dummy-secret" not in result.stdout + result.stderr
        assert config.read_bytes() == b"untouched" and not list(outside.iterdir())
        return result

    # Fail only after the first candidate passes its direct tool check.
    launcher = checkout / "start-skillbridge.cmd"
    original = launcher.read_bytes()
    launcher.write_bytes(
        b'@if exist ".venv\\skillbridge-runtimes\\active.json" exit /b 2\r\n' + original
    )
    failed = run("upgrade.cmd", False)
    assert "Restored the previous selection" in failed.stderr
    assert not state.exists()
    # Healthy but stale: the same five tools from the base interpreter
    # must not pass the managed check after switching to the candidate.
    launcher.write_bytes(
        b'@echo off\r\n'
        b'@if not exist ".venv\\skillbridge-runtimes\\active.json" goto normal\r\n'
        b'@".venv\\Scripts\\python.exe" -I -B -m skillbridge\r\n'
        b'@exit /b %errorlevel%\r\n:normal\r\n' + original
    )
    stale = run("upgrade.cmd", False)
    assert "Restored the previous selection" in stale.stderr
    assert not state.exists()
    launcher.write_bytes(original)

    run("upgrade.cmd", True)
    selected = json.loads(state.read_bytes())
    assert selected["active"][1] == target
    assert selected["previous"] == ["base", "0.5.99"]
    assert f"SkillBridge {target} " in run("check-install.cmd", True).stdout
    run("upgrade.cmd", False)
    assert json.loads(state.read_bytes()) == selected
    run("rollback.cmd", True)
    assert json.loads(state.read_bytes()) == {"active": ["base", "0.5.99"], "previous": None}
    assert "SkillBridge 0.5.99 " in run("check-install.cmd", True).stdout
    run("rollback.cmd", False)
