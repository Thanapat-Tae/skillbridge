"""Regression checks for the frozen Phase 2 experiment, independent of model calls."""

import asyncio
import hashlib
import importlib.util
from pathlib import Path
from types import SimpleNamespace

import pytest


TESTS = Path(__file__).resolve().parent
VOTES = TESTS / "selection_v1_votes.txt"
SPEC = importlib.util.spec_from_file_location("selection_v1", TESTS.parent / "benchmarks/selection_v1.py")
trial = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(trial)


def test_locked_inputs_and_eligible_candidates():
    catalog, rows = trial.fixture()
    digest = hashlib.sha256(VOTES.read_text(encoding="utf-8").encode()).hexdigest()
    assert digest == "e0938d8084c64723a0b4dfe3222840d28ba334126c1a5a107129f656d85b8c91"
    ballots = trial.read_votes(VOTES, rows)
    assert len(ballots) == 6
    automatic = {n for n, (p, _) in catalog.items() if p == "auto"}
    assert len(automatic) == 36
    assert sum(v == "-" for _, _, v in rows.values()) == 20
    for idx, (label, _, expected) in rows.items():
        if label == "explicit":
            assert catalog[expected][0] in {"manual", "restricted"}
        else:
            assert expected in automatic or expected == "-"


@pytest.mark.parametrize("change", ["missing", "duplicate", "empty", "unexpected"])
def test_reject_malformed_votes(tmp_path, change):
    path = tmp_path / "votes.txt"
    lines = VOTES.read_text(encoding="utf-8").splitlines()
    if change == "missing":
        lines.pop()
    elif change == "duplicate":
        lines.append(lines[-1])
    elif change == "empty":
        lines[1] = "001 ? a a a a a"
    else:
        lines[1] = "001 a a ?a a a a"
    path.write_text("\n".join(lines), encoding="utf-8")
    with pytest.raises(ValueError):
        trial.read_votes(path, trial.fixture()[1])


def test_deferral_cost_and_policy_guard():
    class Client:
        async def call_tool(self, tool, args):
            assert tool == "load_skill" and args == {"name": "ok"}
            return SimpleNamespace(isError=False, content=[SimpleNamespace(text="Synthetic ok\n")])

    rows = {"001": ("clear", "Task", "ok"), "002": ("policy", "Other", "-")}
    votes = {"001": ("?", "ok"), "002": ("hidden", "hidden")}
    search = {"needs_fallback": True, "skills": []}
    compact = {"skills": [{"name": "ok"}]}
    full = {"skills": [{"name": "ok"}, {"name": "hidden"}]}
    result = asyncio.run(trial.score(Client(), "search1", votes, rows, compact, full,
                                     {"ok"}, dict.fromkeys(rows, search)))
    counts = result["counts"]
    assert counts["first"] == 0 and counts["final"] == 1
    assert counts["wrong_choices_to_load"] == counts["blocked"] == 1
    assert counts["loads"] == 1 and counts["wrong_loads"] == 0
    assert counts["bytes"] == 2 * (trial.size(search) + trial.size(compact)) + trial.size(full)
