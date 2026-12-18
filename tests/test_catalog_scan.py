"""Check serial and concurrent discovery against the same synthetic library."""
import threading

import pytest
import yaml

from skillbridge import catalog
from skillbridge.__main__ import compact_preview
from skillbridge.inspection import AliasTrackingLoader
from skillbridge.library import SkillError
from skillbridge.search import search
from test_recovery import create, manifest


def test_bounded_ordered_scan_rechecks_policies_and_links(tmp_path, monkeypatch):
    root = tmp_path.resolve()
    first, second = root / "a", root / "b"
    names = [f"example-{n:03d}" for n in range(96)]
    for name in reversed(names):
        create(first, name)
    for index in (0, 25, 50, 75):
        (first / names[index] / "SKILL.md").write_bytes(b"Broken")
        create(second, names[index])
    protected = first / names[5]
    (protected / "agents").mkdir()
    policy = protected / "agents" / "openai.yaml"
    policy.write_bytes(b"policy:\n  allow_implicit_invocation: false\n")
    private = root / "private"
    private.write_bytes(manifest(names[6], "Do not read").encode())
    linked = first / names[6] / "SKILL.md"
    linked.unlink()
    linked.hardlink_to(private)
    roots = (first, second)

    def results():
        return (catalog.list_skill_metadata(roots),
                catalog.list_skill_metadata(roots, preview=compact_preview),
                search(roots, names[5]))

    monkeypatch.setattr(catalog, "_SCAN_WORKERS", 1)
    expected = results()
    assert [e.name for e in expected[0].errors] == [names[i] for i in (0, 6, 25, 50, 75)]
    assert names[5] not in [s.name for s in expected[1].skills]

    monkeypatch.setattr(catalog, "_SCAN_WORKERS", 4)
    original = catalog.find_skill
    gate = threading.Barrier(4, timeout=8)
    seen = set()
    lock = threading.Lock()

    def overlap(*args, **kwargs):
        with lock:
            thread = threading.get_ident()
            new = thread not in seen
            seen.add(thread)
        if new:
            gate.wait()
        return original(*args, **kwargs)

    with monkeypatch.context() as patch:
        patch.setattr(catalog, "find_skill", overlap)
        assert catalog.list_skill_metadata(roots, preview=compact_preview) == expected[1]
    assert len(seen) == 4
    assert results() == expected
    policy.write_bytes(b"policy:\n  allow_implicit_invocation: true\n")
    assert search(roots, names[5]).skills[0].name == names[5]


def test_plain_headers_match_portable_loader(monkeypatch):
    def outcome(header, name, loader):
        try:
            doc = catalog.compose_frontmatter(header, loader)
            return catalog.document_metadata(name, doc)
        except SkillError as err:
            return str(err)

    for loader in (yaml.SafeLoader, AliasTrackingLoader):
        for name in ("alpha", "false", "null", "2001-01-01", "12", "a-1"):
            for desc in ("A simple guide.", "Yes", "Null", "on", "abc  ", "Run Python (3.12)"):
                header = f"name: {name}\ndescription: {desc}\n"
                actual = outcome(header, name, loader)
                with monkeypatch.context() as patch:
                    patch.setattr(catalog, "_FAST_LOADER", None)
                    assert outcome(header, name, loader) == actual


def test_complex_or_restricted_headers_keep_alias_tracking(monkeypatch):
    def reject(*args, **kwargs):
        pytest.fail("Unexpected fast loader")

    monkeypatch.setattr(catalog, "_FAST_LOADER", reject)
    for desc in ("A guide\ndisable-model-invocation: true",
                 "A guide\nextra: &rule false\ndisable-model-invocation: *rule",
                 "A guide\nname: alpha", "A guide # comment", "A guide: value",
                 '"escaped\\nvalue"', "ภาษาไทย", "A guide\nmore: [", "A guide\n<<: *rule"):
        try:
            catalog.compose_frontmatter(f"name: alpha\ndescription: {desc}\n", AliasTrackingLoader)
        except SkillError:
            pass
