"""Windows launcher management. The MCP server never imports this file."""

import json
import os
from pathlib import Path
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import tomllib


ROOT = Path(__file__).resolve().parent
BASE = ROOT / ".venv"
STORE = BASE / "skillbridge-runtimes"


def version_key(version):
    match = re.fullmatch(r"(\d+)\.(\d+)\.(\d+)(?:rc(\d+))?", version, re.ASCII)
    if not match:
        raise ValueError("Unsupported release version")
    major, minor, patch, rc = match.groups()
    return int(major), int(minor), int(patch), rc is None, int(rc or 0)


def validate(entry):
    if (not isinstance(entry, list) or len(entry) != 2
            or not all(isinstance(item, str) for item in entry)
            or not re.fullmatch(r"base|env-[0-9a-f]{32}", entry[0])):
        raise ValueError("Invalid runtime selection")
    version_key(entry[1])


def plain(path):
    info = path.lstat()
    attributes = getattr(info, "st_file_attributes", 0)
    if stat.S_ISLNK(info.st_mode) or attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT:
        raise ValueError("Linked runtime path")
    return info


def interpreter(entry):
    validate(entry)
    folder = BASE
    if entry[0] != "base":
        plain(STORE)
        folder = STORE / entry[0]
        plain(folder)
    plain(folder / "Scripts")
    exe = folder / "Scripts" / "python.exe"
    if not stat.S_ISREG(plain(exe).st_mode):
        raise ValueError("Invalid interpreter")
    return exe


def read_state():
    path = STORE / "active.json"
    try:
        plain(STORE)
        info = plain(path)
    except FileNotFoundError:
        return None
    if not stat.S_ISREG(info.st_mode) or info.st_size > 1024 or info.st_nlink != 1:
        raise ValueError("Invalid state file")
    state = json.loads(path.read_bytes())
    if not isinstance(state, dict) or set(state) != {"active", "previous"}:
        raise ValueError("Invalid runtime state")
    validate(state["active"])
    if state["previous"] is not None:
        validate(state["previous"])
        if state["active"][0] == state["previous"][0]:
            raise ValueError("Duplicate runtime")
    return state


def write_state(state):
    path = STORE / "active.json"
    if state is None:
        path.unlink()
        return
    pending = tempfile.NamedTemporaryFile(dir=STORE, delete=False)
    try:
        with pending as dest:
            dest.write(json.dumps(state).encode("ascii"))
            dest.flush()
            os.fsync(dest.fileno())
        os.replace(pending.name, path)
    finally:
        Path(pending.name).unlink(missing_ok=True)


def switch(candidate, current, check, *, rollback=False):
    original = read_state()
    check(candidate, False)
    if read_state() != original:
        raise ValueError("Selection changed during verification")
    try:
        write_state({"active": candidate, "previous": None if rollback else current})
        check(candidate, True)
    except BaseException:
        if read_state() != original:
            write_state(original)
            print("Restored the previous selection. Rechecking it now.", file=sys.stderr)
            check(current, True)
        raise


def environment():
    # Ignore inherited installer destinations and project overrides. A check
    # uses synthetic roots exclusively, even when run from a tunnel shell.
    return {k: v for k, v in os.environ.items()
            if (not k.startswith("UV_") or k in {"UV_OFFLINE", "UV_CACHE_DIR"})
            and k not in {"SKILLBRIDGE_ROOTS", "CONTROL_PLANE_API_KEY", "VIRTUAL_ENV",
                          "PYTHONHOME", "PYTHONPATH"}}


def check(entry, launcher):
    command = [interpreter(entry), "-I", "-B", ROOT / "tests/check_install.py",
               "--expected-version", entry[1]]
    if launcher:
        command.append("--launcher")
    subprocess.run(command, cwd=ROOT, env=environment(), check=True)


def build(target):
    uv = shutil.which("uv.exe")
    if not uv:
        sys.exit("Install uv before upgrading.")
    folder = STORE / ("env-" + os.urandom(16).hex())
    folder.mkdir()
    entry = [folder.name, target]

    def run(*args):
        subprocess.run([uv, "--no-config", *args], env=environment(), cwd=ROOT, check=True)

    run("venv", "--python", sys.executable, folder)
    exe = interpreter(entry)
    run("pip", "install", "--python", exe, ROOT)
    run("pip", "check", "--python", exe)
    return entry


def change(action, state):
    from importlib.metadata import PackageNotFoundError, version

    try:
        current = state["active"] if state else ["base", version("skillbridge")]
    except PackageNotFoundError:
        sys.exit("Original installation missing. Use a fresh checkout.")
    if action == "rollback":
        if not state or state["previous"] is None:
            sys.exit("No previous runtime is available.")
        candidate = state["previous"]
    else:
        with (ROOT / "pyproject.toml").open("rb") as src:
            target = tomllib.load(src)["project"]["version"]
        if version_key(target) <= version_key(current[1]):
            sys.exit("The checkout must be newer than the active installation.")
        check(current, True)
        print(f"Preparing SkillBridge {target} in a separate environment.", flush=True)
        candidate = build(target)
    switch(candidate, current, check, rollback=action == "rollback")
    print(f"Local launcher now selects SkillBridge {candidate[1]}.")
    print("Start a new session to use it. Tunnel profiles are unchanged.")


def main(action):
    plain(BASE)
    if action in ("start", "check"):
        state = read_state()
        if action == "check":
            if state:
                check(state["active"], True)
            else:
                subprocess.run([sys.executable, "-I", "-B", ROOT / "tests/check_install.py",
                                "--launcher"], env=environment(), check=True)
            return
        exe = interpreter(state["active"]) if state else sys.executable
        # During a managed check, confirm the launcher selected the interpreter
        # whose package the checker already verified. Never launch the hint.
        expected = os.environ.pop("SKILLBRIDGE_CHECK_PYTHON", None)
        if expected is not None:
            if Path(expected) != Path(exe):
                sys.exit("Launcher interpreter mismatch.")
            print("SkillBridge launcher selection verified", file=sys.stderr, flush=True)
        sys.exit(subprocess.call([exe, "-I", "-B", "-m", "skillbridge"], cwd=ROOT))
    if action not in ("upgrade", "rollback"):
        sys.exit("Unknown launcher action.")
    import msvcrt

    STORE.mkdir(exist_ok=True)
    plain(STORE)
    # Windows releases this byte-range lock even when the process exits early.
    with (STORE / "switch.lock").open("a+b") as lock:
        try:
            msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
        except OSError:
            sys.exit("Another switch is running or the runtime lock is unavailable.")
        change(action, read_state())


if __name__ == "__main__":
    try:
        main(sys.argv[1])
    except (OSError, ValueError, KeyError, subprocess.CalledProcessError):
        sys.exit("Local runtime operation failed. See docs/troubleshooting.md.")
