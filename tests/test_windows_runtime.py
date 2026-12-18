"""Exercise the local Windows runtime switch without touching a real install."""
import importlib.util
import json
from pathlib import Path
import subprocess

import pytest


REPO = Path(__file__).resolve().parents[1]


@pytest.fixture
def runtime(tmp_path, monkeypatch):
    spec = importlib.util.spec_from_file_location("windows_runtime", REPO / "windows_runtime.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    monkeypatch.setattr(module, "STORE", tmp_path / "runtimes")
    module.STORE.mkdir()
    return module


OLD = ["base", "0.4.0"]
NEW = ["env-" + "a" * 32, "0.6.0"]


def test_failed_preflight_keeps_previous_selection(runtime):
    def reject(*args, **kwargs):
        raise subprocess.CalledProcessError(2, "check")

    with pytest.raises(subprocess.CalledProcessError):
        runtime.switch(NEW, OLD, reject)
    assert runtime.read_state() is None


@pytest.mark.parametrize("previous", [None, {"active": OLD, "previous": None}])
def test_failed_launcher_check_restores_exact_state(runtime, previous):
    if previous:
        runtime.write_state(previous)
    seen = []

    def check(selection, launcher):
        seen.append((selection, launcher))
        if launcher and selection == NEW:
            assert runtime.read_state()["active"] == NEW
            raise subprocess.CalledProcessError(2, "check")

    with pytest.raises(subprocess.CalledProcessError):
        runtime.switch(NEW, OLD, check)
    assert runtime.read_state() == previous
    assert seen == [(NEW, False), (NEW, True), (OLD, True)]


def test_rollback_does_not_lose_last_working_environment(runtime):
    def check(selection, launcher):
        if launcher:
            assert runtime.read_state()["active"] == selection

    runtime.switch(NEW, OLD, check)
    assert runtime.read_state() == {"active": NEW, "previous": OLD}
    runtime.switch(OLD, NEW, check, rollback=True)
    assert runtime.read_state() == {"active": OLD, "previous": None}


@pytest.mark.parametrize("invalid", [
    None, {}, {"active": OLD}, {"active": OLD, "previous": OLD},
    {"active": ["../other", "0.4.0"], "previous": None},
    {"active": ["base", "0.4.0 & dir"], "previous": None},
    {"active": NEW, "previous": [r"C:\other", "0.4.0"]},
])
def test_invalid_state_is_never_a_launch_command(runtime, invalid):
    (runtime.STORE / "active.json").write_text(json.dumps(invalid))
    with pytest.raises(ValueError):
        runtime.read_state()


def test_linked_runtime_is_rejected(runtime, tmp_path):
    foreign = tmp_path / "foreign"
    foreign.mkdir()
    try:
        (runtime.STORE / NEW[0]).symlink_to(foreign, target_is_directory=True)
    except OSError:
        pytest.skip("Creating directory symlinks is unavailable")
    with pytest.raises(ValueError):
        runtime.interpreter(NEW)


def test_failed_atomic_replace_leaves_old_selection(runtime, monkeypatch):
    runtime.write_state({"active": OLD, "previous": None})

    def fail(*args):
        raise PermissionError("busy")

    monkeypatch.setattr(runtime.os, "replace", fail)
    with pytest.raises(PermissionError):
        runtime.write_state({"active": NEW, "previous": OLD})
    assert runtime.read_state()["active"] == OLD
    assert [p.name for p in runtime.STORE.iterdir()] == ["active.json"]


def test_version_order(runtime):
    assert runtime.version_key("0.7.0rc1") < runtime.version_key("0.7.0")
    assert runtime.version_key("0.10.0") > runtime.version_key("0.9.0")
    with pytest.raises(ValueError):
        runtime.version_key("broken")
