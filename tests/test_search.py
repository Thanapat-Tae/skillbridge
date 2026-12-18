"""Search behavior and real stdio policy regressions. Synthetic manifests only."""

from pathlib import Path

import pytest
from test_server import run_client


def make(root: Path, name: str, description: str, header="", policy=None):
    folder = root / name
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "SKILL.md").write_text(
        f"---\nname: {name}\ndescription: {description}\n{header}---\nBodyMarker",
        encoding="utf-8",
    )
    if policy is not None:
        (folder / "agents").mkdir()
        (folder / "agents/openai.yaml").write_text(policy, encoding="utf-8")
    return folder


def test_search_stdio_policy_and_schema(tmp_path):
    first, second = (tmp_path.resolve() / x for x in ("first", "second"))
    make(first, "hand-only", "needle", "disable-model-invocation: true\n")
    make(second, "hand-only", "needle")
    make(first, "restricted", "needle", policy="policy:\n  allow_implicit_invocation: false")
    make(first, "ambiguous", "needle", policy="policy:\n  allow_implicit_invocation: maybe")
    make(first, "invalid", "needle", policy="not: [")
    make(first, "ok", "visible " + "x" * 90 + " needle")
    make(first, "plain", "unrelated")
    (first / "plain" / "needle.md").write_text("needle", encoding="utf-8")
    for i in range(7):
        (first / f"broken-{i}").mkdir()

    async def checks(session):
        tool = next(t for t in (await session.list_tools()).tools if t.name == "search_skills")
        assert tool.annotations.readOnlyHint
        schema = tool.inputSchema
        assert schema["required"] == ["query"]
        assert schema["additionalProperties"] is False
        assert schema["properties"]["limit"]["default"] == 5

        async def query(text):
            result = await session.call_tool("search_skills", {"query": text})
            assert not result.isError
            return result.structuredContent

        r = await query("needle")
        assert r["skills"] == [{"name": "ok", "description": "visible " + "x" * 71 + "…"}]
        assert len(r["errors"]) == 5 and r["error_count"] == 7
        assert not r["has_more"] and r["needs_fallback"]
        for text in ("hand-only", "restricted", "ambiguous", "invalid", "BodyMarker", "../BodyMarker"):
            assert not (await query(text))["skills"]
        for args in ({"query": " "}, {"query": "z" * 513}, {"query": 4}, {},
                     {"query": "needle", "path": "../"}, {"query": "x", "limit": True},
                     {"query": "x", "limit": 0}, {"query": "x", "limit": 21},
                     {"query": "x", "limit": "3"}):
            assert (await session.call_tool("search_skills", args)).isError, args
        assert not (await session.call_tool("load_skill", {"name": "hand-only"})).isError
        # Change policy between calls. Stale metadata must not survive the scan.
        folder = first / "ok" / "agents"
        folder.mkdir()
        (folder / "openai.yaml").write_text("policy:\n  allow_implicit_invocation: false")
        assert not (await query("needle"))["skills"]

    run_client([first, second], checks, expected_instructions=("search_skills", "list_skills(compact=true)"))


def test_limits_exact_name_tie_and_unicode(tmp_path):
    from skillbridge.search import search

    root = tmp_path.resolve()
    for i in range(23):
        make(root, f"note-{i:02d}", "Café résumés, 例題 and notes.")
    make(root, "notes", "Equal")
    result = search((root,), "NOTES", 1)
    assert [s.name for s in result.skills] == ["notes"]
    assert result.has_more and not result.needs_fallback
    result = search((root,), "ＣＡＦＥ\u0301")
    assert [s.name for s in result.skills] == [f"note-{i:02d}" for i in range(5)]
    assert result.has_more and result.needs_fallback
    assert len(search((root,), "例題", 20).skills) == 20
    for text in ("?!?", "zzunknownzz", "and the"):
        miss = search((root,), text)
        assert not miss.skills and not miss.has_more and miss.needs_fallback


def test_search_entry_policy(tmp_path):
    from skillbridge.search import search
    from skillbridge.library import SkillError

    root = tmp_path.resolve()
    make(root, "pause", "Create context handoff when pausing work")
    make(root, "two", "Widget", "disable-model-invocation: false\n",
         "policy:\n  allow_implicit_invocation: false")
    (make(root, "three", "Widget") / "agents/openai.yaml").mkdir(parents=True)
    assert not search((root,), "widget").skills
    assert search((root,), "checkpoint").skills[0].name == "pause"
    with pytest.raises(SkillError):
        search((root / "missing",), "anything")


def test_search_rejects_linked_manifest(tmp_path):
    from skillbridge.search import search

    root = tmp_path.resolve()
    p = make(root, "unsafe", "exposed") / "SKILL.md"
    (root / "outside.md").hardlink_to(p)
    assert not search((root,), "exposed").skills


def test_invalid_names_links_and_shadowing(tmp_path):
    from skillbridge.search import search

    first, second = [tmp_path.resolve() / name for name in ("first", "second")]
    make(first, "Upper", "shared")
    make(first, ".hidden", "shared")
    make(first, "same", "unrelated")
    make(second, "same", "shared")
    make(second, "unique", "shared")
    result = search((first, second), "shared")
    assert [s.name for s in result.skills] == ["unique"]
    assert not result.errors and not result.has_more


def test_no_inventory_and_compact_parity(tmp_path, monkeypatch):
    from skillbridge import inspection
    from skillbridge.__main__ import compact_preview
    from skillbridge.catalog import list_skill_metadata
    from skillbridge.search import search

    def forbidden(*args):
        pytest.fail("Search scanned supporting files")

    monkeypatch.setattr(inspection, "list_skill_files", forbidden)
    root = tmp_path.resolve()
    make(root, "alpha", "shared cats")
    make(root, "beta", "shared dogs")
    compact = list_skill_metadata((root,), preview=compact_preview)
    assert search((root,), "shared").skills == compact.skills
    assert search((root,), "DOGS", 1).skills[0].name == "beta"


def test_exact_order_is_stable_and_does_not_mutate_metadata():
    from skillbridge.catalog import SkillMetadata
    from skillbridge.search import rank

    entries = [
        SkillMetadata("zulu", "query " * 30),
        SkillMetadata("alpha", "query"),
        SkillMetadata("query", "Different"),
    ]
    for values in (entries, entries[::-1]):
        result, more, hint = rank(values, "query", 3)
        assert [s.name for s in result] == ["query", "alpha", "zulu"]
        assert not more and not hint
        assert result[-1].description.endswith("…")
    assert entries[0].description == "query " * 30


def test_policy_path_escape_never_authorizes_a_match(tmp_path):
    from skillbridge.search import search

    root = tmp_path.resolve()
    restricted = make(root, "restricted", "needle")
    (restricted / "agents").mkdir()
    target = root / "external.yaml"
    target.write_text("policy:\n  allow_implicit_invocation: true")
    (restricted / "agents/openai.yaml").hardlink_to(target)
    assert not search((root,), "needle").skills


def test_word_pairs_and_acronym_plurals():
    from skillbridge.catalog import SkillMetadata
    from skillbridge.search import rank

    entries = [
        SkillMetadata("alpha", "Audit cache and restore image"),
        SkillMetadata("zulu", "Audit image cache and restore"),
        SkillMetadata("third", "Compare UIDs"),
    ]
    assert rank(entries, "image cache", 1)[0][0].name == "zulu"
    assert rank(entries, "uid", 1)[0][0].name == "third"
    assert rank(entries, "UIDs", 1)[0][0].name == "third"


def test_equal_scores_favor_short_descriptions_and_keep_cutoff_hint():
    from skillbridge.catalog import SkillMetadata
    from skillbridge.search import rank

    entries = [
        SkillMetadata("alpha", "Trace export errors in a detailed report"),
        SkillMetadata("zulu", "Trace export errors"),
        SkillMetadata("bravo", "Trace export errors"),
    ]
    for ordering in (entries, entries[::-1]):
        result, more, hint = rank(ordering, "trace export errors", 2)
        assert [x.name for x in result] == ["bravo", "zulu"]
        assert more and hint
        assert not rank(ordering, "trace export errors", 3)[2]


def test_sparse_and_numeric_matches_do_not_suppress_fallback():
    from skillbridge.catalog import SkillMetadata
    from skillbridge.search import rank

    entry = SkillMetadata("trace-export", "Capture 2025 40 90")
    assert rank([entry], "trace export", 5)[2] is False
    assert rank([entry], "trace export public data across systems", 5)[2]
    numeric, _, hint = rank([entry], "2025 40 90", 5)
    assert numeric and hint
    assert not rank([entry], "trace-export", 1)[2]


def test_decision_vocabulary_and_common_filler_words():
    from skillbridge.catalog import SkillMetadata
    from skillbridge.search import rank

    entries = [SkillMetadata("one", "deciding"), SkillMetadata("two", "between")]
    result, _, _ = rank(entries, "choice between", 5)
    assert [s.name for s in result] == ["one"]
