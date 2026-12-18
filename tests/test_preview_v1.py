"""Phase 2.1 uses only the two frozen synthetic libraries."""

import hashlib
import importlib.util
from pathlib import Path

import pytest


TESTS = Path(__file__).resolve().parent
SPEC = importlib.util.spec_from_file_location("preview_v1", TESTS.parent / "benchmarks/preview_v1.py")
study = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(study)


def test_two_sentence_move_preserves_words_and_policies():
    common = "語" * 90 + ". "
    before = {
        "first": ("auto", common + "In one direction."),
        "second": ("auto", common + "In the reverse direction."),
        "third": ("manual", common + "Only on request."),
        "fourth": ("restricted", common + "Only on request."),
        "fifth": ("ambiguous", common + "Unknown policy."),
        "other": ("auto", "A brief description."),
    }
    after = study.frontload(before)
    assert before["first"][1] == common + "In one direction."
    assert after["first"][1] == "In one direction. " + common.rstrip()
    assert after["second"][1] == "In the reverse direction. " + common.rstrip()
    assert {k for k in before if before[k] != after[k]} == {"first", "second"}
    assert all(len(study.prefix(text)) <= 80 for _, text in after.values())


@pytest.mark.parametrize("tail", ["Same.", "A second. A third.", "No period", "界" * 79 + "."])
def test_skip_whole_group_if_unsafe(tail):
    common = "A" * 81 + ". "
    initial = {"one": ("auto", common + "Same."), "two": ("auto", common + tail)}
    assert study.frontload(initial) == initial


def test_earlier_fixture_is_unchanged():
    catalog, _ = study.trial.fixture()
    changed = study.frontload(catalog)
    assert sum(changed[n] != entry for n, entry in catalog.items()) == 8
    assert study.prefix("a" * 80) == "a" * 80
    assert study.prefix("a" * 81) == "a" * 79 + "…"


def test_frozen_preview_ballots_and_pair_count():
    path = TESTS / "preview_v1_votes.txt"
    digest = hashlib.sha256(path.read_text(encoding="utf-8").encode()).hexdigest()
    assert digest == "352df1a25cc63483089a0e059261958fea6ae929c0f92e0b8cc75f50aaa69233"
    baseline, rows = study.inputs()
    variant = study.frontload(baseline)
    assert sum(variant[n] != baseline[n] for n in baseline) == 10
    assert {n for n in baseline if baseline[n] != variant[n]} <= {
        n for n, (policy, _) in baseline.items() if policy == "auto"
    }
    votes = study.trial.read_votes(path, rows, stems=study.STEMS)
    assert len(votes) == 6
    assert all(len(v) == len(rows) == 100 for v in votes.values())
