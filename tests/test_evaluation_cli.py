"""The local search evaluator must not echo private paths on input failures."""

import os
from pathlib import Path
import subprocess
import sys

import pytest


@pytest.mark.parametrize("missing", ["root", "cases"])
def test_evaluator_input_error_omits_paths(tmp_path, missing):
    import skillbridge

    root = tmp_path / "private-library"
    cases = tmp_path / "private-cases.json"
    if missing == "root":
        cases.write_text('[[null, "sample"]]', encoding="utf-8")
    else:
        root.mkdir()
    script = Path(__file__).resolve().parents[1] / "benchmarks/evaluate_search.py"
    env = dict(os.environ, SKILLBRIDGE_ROOTS=str(root),
               PYTHONPATH=str(Path(skillbridge.__file__).resolve().parents[1]))
    result = subprocess.run([sys.executable, "-B", script, cases], env=env,
                            capture_output=True, text=True, timeout=30)
    assert result.returncode != 0 and not result.stdout
    assert "private-" not in result.stderr and "Traceback" not in result.stderr
