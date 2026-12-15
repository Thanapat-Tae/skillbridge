"""Regressions for two catalog authorization defects found in review of 893e72e.

1. Root replacement during enumeration: names listed from a directory the operator never
   authorized must not reach any MCP response, including per-skill error entries.
2. Case-insensitive lookup: the catalog must make the same accept, reject and root
   precedence decision as an exact-name load, so a link spelled with different case in an
   earlier root still blocks the name.

Both run in-process through a real MCP session so every response is the serialized one.
Defect 1 injects the root swap at the moment of the first directory listing, which makes
the race deterministic. Defect 2 needs a case-insensitive lookup: Windows provides one
natively; elsewhere a fixture makes the final path component's lstat ignore case, which
models the volumes the POSIX branch of find_skill already has to handle.
"""

import asyncio
import json
import os
from pathlib import Path

from mcp.shared.memory import create_connected_server_and_client_session
import pytest

from skillbridge.__main__ import create_server
from test_server import create_link_or_skip


SECRET = "Private fixture"
OUTSIDE_NAMES = ("outside-listed", "outside-no-manifest", "outside-bad-yaml")
LINK_KINDS = ["symlink", *(["junction"] if os.name == "nt" else [])]


def link_directory(kind, target, link):
    if kind == "junction":
        from _winapi import CreateJunction
        CreateJunction(str(target), str(link))
    else:
        Path(link).symlink_to(target, target_is_directory=True)


def unlink_directory(link):
    os.rmdir(link) if os.name == "nt" else os.unlink(link)


def require_link(kind, target, probe):
    create_link_or_skip(kind, lambda s, d: link_directory(kind, s, d), target, probe)
    unlink_directory(probe)


def manifest(name, description="Legit"):
    return f"---\nname: {name}\ndescription: {description}\n---\nBody of {name}\n"


def write_skill(root, name, text):
    (root / name).mkdir(parents=True)
    if text is not None:
        (root / name / "SKILL.md").write_bytes(text.encode())


def session_call(roots, *calls):
    """Return the serialized MCP result of each (tool, arguments) call."""
    server = create_server(tuple(roots))

    async def run():
        async with create_connected_server_and_client_session(server._mcp_server) as session:
            return [(await session.call_tool(tool, args)).model_dump(mode="json")
                    for tool, args in calls]

    return asyncio.run(asyncio.wait_for(run(), timeout=20))


def listed_names(result):
    """Every skill name a list_skills result reports, as skill or as error entry."""
    structured = result.get("structuredContent") or {}
    return ({skill["name"] for skill in structured.get("skills", [])}
            | {error["name"] for error in structured.get("errors", [])})


def inject_at_first_listing(monkeypatch, root, before, after=None):
    """Run `before` just before `root` is first listed and `after` just after it was opened."""
    fired = []

    def wrap(real):
        def listing(path=".", *args, **kwargs):
            if not fired and os.fspath(path) == os.fspath(root):
                fired.append(True)
                before()
                try:
                    return real(path, *args, **kwargs)
                finally:
                    if after:
                        after()
            return real(path, *args, **kwargs)
        return listing

    monkeypatch.setattr(os, "scandir", wrap(os.scandir))
    monkeypatch.setattr(os, "listdir", wrap(os.listdir))
    return fired


@pytest.fixture
def homes(tmp_path):
    """A legitimate root under `home` and an attacker tree of the same shape under `evil`."""
    tmp_path = tmp_path.resolve()
    home, evil = tmp_path / "home", tmp_path / "evil"
    write_skill(home / "skills", "legit", manifest("legit"))
    write_skill(evil / "skills", "outside-listed", manifest("outside-listed", SECRET))
    write_skill(evil / "skills", "outside-no-manifest", None)
    write_skill(evil / "skills", "outside-bad-yaml", "---\nname: outside-bad-yaml\ndescription: [x\n---\n")
    return tmp_path, home, evil


def test_catalog_without_interference_lists_the_legitimate_skill(homes):
    _, home, _ = homes
    [result] = session_call([home / "skills"], ("list_skills", {}))
    assert result["structuredContent"] == {
        "skills": [{"name": "legit", "description": "Legit"}], "errors": [],
    }


@pytest.mark.parametrize("kind", LINK_KINDS)
@pytest.mark.parametrize("swapped", ["root", "ancestor"])
@pytest.mark.parametrize("restored", [False, True], ids=["stays-swapped", "restored-after-open"])
@pytest.mark.parametrize("args", [{}, {"compact": True}])
def test_unauthorized_enumeration_never_contributes_names(homes, monkeypatch, kind, swapped, restored, args):
    tmp_path, home, evil = homes
    require_link(kind, evil, tmp_path / "probe")
    root = home / "skills"
    replaced, target = (root, evil / "skills") if swapped == "root" else (home, evil)
    parked = replaced.with_name(replaced.name + "-parked")

    def swap_in():
        replaced.rename(parked)
        link_directory(kind, target, replaced)

    def swap_out():
        unlink_directory(replaced)
        parked.rename(replaced)

    # The root passes the up-front inspection, then is replaced before it is enumerated.
    fired = inject_at_first_listing(monkeypatch, root, swap_in, swap_out if restored else None)
    [result] = session_call([root], ("list_skills", args))

    assert fired, "the root was never listed, so the replacement was never exercised"
    flattened = json.dumps(result)
    assert SECRET not in flattened
    assert not [name for name in OUTSIDE_NAMES if name in flattened], flattened
    # Whatever is reported must exist in the authorized root, nothing else.
    assert listed_names(result) <= {"legit"}, result


@pytest.fixture
def case_insensitive_lookup(monkeypatch):
    """Make `Foo` and `foo` the same directory entry for the lookups the library performs."""
    if os.name == "nt":
        return "native"
    real_lstat = Path.lstat

    def lstat(self):
        try:
            return real_lstat(self)
        except FileNotFoundError:
            for sibling in os.listdir(self.parent):
                if sibling.lower() == self.name.lower():
                    return real_lstat(self.parent / sibling)
            raise

    monkeypatch.setattr(Path, "lstat", lstat)
    return "emulated"


@pytest.fixture
def two_roots(tmp_path):
    tmp_path = tmp_path.resolve()
    first, second, outside = tmp_path / "first", tmp_path / "second", tmp_path / "outside"
    first.mkdir()
    write_skill(second, "foo", manifest("foo", "Second root"))
    write_skill(outside, "private", manifest("foo", SECRET))
    return tmp_path, first, second, outside


def outcome(result):
    return None if result["isError"] else result["content"][0]["text"]


@pytest.mark.parametrize("kind", LINK_KINDS)
def test_cased_link_in_earlier_root_blocks_the_name_for_load_and_catalog(
    two_roots, case_insensitive_lookup, kind,
):
    tmp_path, first, second, outside = two_roots
    require_link(kind, outside / "private", tmp_path / "probe")
    link_directory(kind, outside / "private", first / "Foo")

    listing, load = session_call([first, second], ("list_skills", {}), ("load_skill", {"name": "foo"}))

    assert load["isError"] and "Unauthorized path" in load["content"][0]["text"]
    assert SECRET not in json.dumps([listing, load])
    # Discovery must make the decision the exact-name load made: not listed, not reported.
    assert listing["structuredContent"] == {"skills": [], "errors": []}


def test_cased_directory_in_earlier_root_is_skipped_for_load_and_catalog(two_roots, case_insensitive_lookup):
    _, first, second, _ = two_roots
    write_skill(first, "Foo", manifest("foo", "Wrong case"))

    listing, load = session_call([first, second], ("list_skills", {}), ("load_skill", {"name": "foo"}))

    assert outcome(load) == manifest("foo", "Second root")
    assert listing["structuredContent"] == {
        "skills": [{"name": "foo", "description": "Second root"}], "errors": [],
    }


# inspect_skill: enumeration must never authorize a name (plan v0.3.0, section 11) --------

CANARY = "OUTSIDE-CANARY"


def inject_at_directory(monkeypatch, index, phase, before, after=None):
    """Around the `index`-th directory the inventory opens: run `before` just before it is
    opened ("open") or just after, before it is listed ("list"), and `after` once that step
    has happened."""
    from skillbridge import library

    calls, fired = [0], []
    real_init, real_entries = library.VerifiedDirectory.__init__, library.VerifiedDirectory.entries

    def around(step):
        fired.append(True)
        before()
        try:
            return step()
        finally:
            if after:
                after()

    def init(self, *args, **kwargs):
        calls[0] += 1
        self._injected = calls[0] == index
        if self._injected and phase == "open":
            return around(lambda: real_init(self, *args, **kwargs))
        return real_init(self, *args, **kwargs)

    def entries(self):
        if getattr(self, "_injected", False) and phase == "list":
            self._injected = False
            listing = real_entries(self)
            # Start the listing while the swap is in place, so it really reads during it.
            first = around(lambda: next(listing, None))

            def resumed():
                try:
                    if first is not None:
                        yield first
                    yield from listing
                finally:
                    listing.close()

            return resumed()
        return real_entries(self)

    monkeypatch.setattr(library.VerifiedDirectory, "__init__", init)
    monkeypatch.setattr(library.VerifiedDirectory, "entries", entries)
    return fired


@pytest.fixture
def inspected_homes(tmp_path):
    """`target` has one subdirectory; the attacker tree has the same shape and canary names."""
    tmp_path = tmp_path.resolve()
    home, evil = tmp_path / "home", tmp_path / "evil"
    write_skill(home / "skills", "target", manifest("target"))
    (home / "skills" / "target" / "references").mkdir()
    (home / "skills" / "target" / "references" / "legit.md").write_bytes(b"legit")
    write_skill(evil / "skills", "target", manifest("target", SECRET))
    (evil / "skills" / "target" / f"{CANARY}.txt").write_bytes(b"x" * 4242)
    (evil / "skills" / "target" / "references").mkdir()
    (evil / "skills" / "target" / "references" / f"{CANARY}.md").write_bytes(b"y" * 4343)
    return tmp_path, home, evil


@pytest.mark.parametrize("kind", LINK_KINDS)
@pytest.mark.parametrize("swapped", ["root", "skill", "references"])
@pytest.mark.parametrize("restored", [False, True], ids=["stays-swapped", "restored-after-open"])
def test_inventory_swap_during_enumeration_never_discloses_outside_names(
    inspected_homes, monkeypatch, kind, swapped, restored,
):
    tmp_path, home, evil = inspected_homes
    require_link(kind, evil, tmp_path / "probe")
    relative = {"root": Path("skills"), "skill": Path("skills/target"),
                "references": Path("skills/target/references")}[swapped]
    replaced, target = home / relative, evil / relative
    parked = replaced.with_name(replaced.name + "-parked")

    def swap_in():
        replaced.rename(parked)
        link_directory(kind, target, replaced)

    def swap_out():
        unlink_directory(replaced)
        parked.rename(replaced)

    # The skill directory is opened first, its only subdirectory second.
    index = 2 if swapped == "references" else 1
    fired = inject_at_directory(monkeypatch, index, "list", swap_in, swap_out if restored else None)
    [result] = session_call([home / "skills"], ("inspect_skill", {"name": "target"}))

    assert fired, "the inventory never listed the swapped directory"
    flattened = json.dumps(result)
    assert CANARY not in flattened and SECRET not in flattened
    assert "4242" not in flattened and "4343" not in flattened
    assert str(evil) not in flattened and str(tmp_path) not in flattened
    files = (result.get("structuredContent") or {}).get("files", [])
    assert {entry["path"] for entry in files} <= {"references/legit.md"}, result


@pytest.mark.parametrize("kind", LINK_KINDS)
def test_cased_link_in_earlier_root_blocks_inspection(two_roots, case_insensitive_lookup, kind):
    tmp_path, first, second, outside = two_roots
    require_link(kind, outside / "private", tmp_path / "probe")
    link_directory(kind, outside / "private", first / "Foo")

    [inspected] = session_call([first, second], ("inspect_skill", {"name": "foo"}))

    assert inspected["isError"] and "Unauthorized path" in inspected["content"][0]["text"]
    assert SECRET not in json.dumps(inspected) and str(tmp_path) not in json.dumps(inspected)


@pytest.mark.parametrize("kind", LINK_KINDS)
@pytest.mark.parametrize("phase", ["open", "list"])
@pytest.mark.parametrize("restored", [False, True], ids=["stays-swapped", "restored"])
def test_inventory_response_never_depends_on_a_replacement_directory(
    tmp_path, monkeypatch, kind, phase, restored,
):
    """The whole response must be the same whatever the replacement holds (review finding 1:
    520 outside entries used to flip the 512-entry warning)."""
    tmp_path = tmp_path.resolve()
    require_link(kind, tmp_path, tmp_path / "probe")
    root = tmp_path / "skills"
    write_skill(root, "target", manifest("target"))
    references = root / "target" / "references"
    references.mkdir()
    (references / "legit.md").write_bytes(b"ok")
    [baseline] = session_call([root], ("inspect_skill", {"name": "target"}))
    assert baseline["structuredContent"]["files"] == [
        {"path": "references/legit.md", "kind": "reference", "size_bytes": 2, "within_read_limit": True},
    ] and not baseline["structuredContent"]["truncated"]

    responses = {}
    for size, hidden in (("small", 0), ("large", 518)):
        outside = tmp_path / f"outside-{size}"
        outside.mkdir()
        for index in range(2):
            (outside / f"{CANARY}-{index}.md").write_bytes(b"z" * 4242)
        for index in range(hidden):
            (outside / f".hidden-{index:03d}").write_bytes(b"")
        parked = references.with_name("references-parked")

        def swap_in():
            references.rename(parked)
            link_directory(kind, outside, references)

        def swap_out():
            unlink_directory(references)
            parked.rename(references)

        with monkeypatch.context() as patch:
            fired = inject_at_directory(patch, 2, phase, swap_in, swap_out if restored else None)
            [responses[size]] = session_call([root], ("inspect_skill", {"name": "target"}))
        assert fired, "the inventory never reached the replaced directory"
        if not restored:
            swap_out()
        flattened = json.dumps(responses[size])
        assert CANARY not in flattened and "4242" not in flattened and str(tmp_path) not in flattened

    assert responses["small"] == responses["large"]
    structured = responses["small"]["structuredContent"]
    if phase == "list" and (restored or os.name != "nt"):
        # Listing is bound to the directory already verified, so a later swap changes nothing.
        # On POSIX its entries are also examined through that directory's descriptor, so the
        # original, authorized object is reported even while its path is replaced.
        assert responses["small"] == baseline
    else:
        # The path was replaced before the directory was opened, or, on Windows, where each
        # entry is reopened by path, before its entries were examined. Its files are withheld,
        # with a fixed warning that says nothing about the replacement.
        assert structured["files"] == [] and structured["truncated"] is True
        assert structured["warnings"] == ["Some supporting files could not be inspected"]


@pytest.mark.parametrize("kind", LINK_KINDS)
def test_compact_rejects_linked_policy_directory(homes, kind):
    base, home, evil = homes
    root = home / "skills"
    (evil / "openai.yaml").write_text("policy: {allow_implicit_invocation: true}\n")
    require_link(kind, evil, base / "probe")
    link_directory(kind, evil, root / "legit" / "agents")
    [listing] = session_call([root], ("list_skills", {"compact": True}))
    assert listing["structuredContent"] == {"skills": [], "errors": []}


@pytest.mark.parametrize("kind", LINK_KINDS)
def test_policy_lookup_rechecks_skill_after_manifest_read(tmp_path, monkeypatch, kind):
    from skillbridge import catalog

    base = tmp_path.resolve()
    root, outside = base / "root", base / "outside"
    outside.mkdir()
    require_link(kind, outside, base / "probe")
    write_skill(root, "demo", manifest("demo"))
    skill = root / "demo"
    (skill / "agents").mkdir()
    (skill / "agents" / "openai.yaml").write_text("policy: {allow_implicit_invocation: false}")
    read = catalog.read_text

    def swap(path, missing):
        text = read(path, missing)
        skill.rename(base / "saved")
        link_directory(kind, outside, skill)
        return text

    monkeypatch.setattr(catalog, "read_text", swap)
    [result] = session_call([root], ("list_skills", {"compact": True}))
    assert (base / "saved").exists()
    assert result["structuredContent"] == {"skills": [], "errors": []}


@pytest.mark.parametrize("kind", ["parent-file", "directory", "denied", "absent", "empty-dir",
                                  pytest.param("fifo", marks=pytest.mark.skipif(
                                      not hasattr(os, "mkfifo"), reason="FIFO requires POSIX"))])
def test_policy_absent_vs_unusable(tmp_path, monkeypatch, kind):
    from skillbridge import library

    root = tmp_path.resolve()
    write_skill(root, "demo", manifest("demo"))
    agents = root / "demo" / "agents"
    policy = agents / "openai.yaml"
    if kind == "parent-file":
        agents.write_text("invalid")
    elif kind != "absent":
        agents.mkdir()
    if kind == "directory":
        policy.mkdir()
    elif kind == "fifo":
        os.mkfifo(policy)
    elif kind == "denied":
        original = library.resolve_plain_path

        def denied(path, *args, **kwargs):
            if path == policy:
                raise PermissionError("private fixture")
            return original(path, *args, **kwargs)

        monkeypatch.setattr(library, "resolve_plain_path", denied)

    listing, inspection = session_call([root], ("list_skills", {"compact": True}),
                                       ("inspect_skill", {"name": "demo"}))
    allowed = kind in ("absent", "empty-dir")
    assert not listing["isError"] and not inspection["isError"]
    assert listed_names(listing) == ({"demo"} if allowed else set())
    assert inspection["structuredContent"]["invocation"] == (
        "automatic" if allowed else "explicit_only"
    )


@pytest.mark.parametrize("empty_agents", [False, True])
def test_missing_policy_rechecks_exact_child(tmp_path, monkeypatch, empty_agents):
    from skillbridge import library

    skill = tmp_path.resolve()
    agents = skill / "agents"
    if empty_agents:
        agents.mkdir()
    verified = []
    original = library._confirm_policy_absence

    def track(path):
        verified.append(path)
        return original(path)

    monkeypatch.setattr(library, "_confirm_policy_absence", track)
    assert library.policy_file(skill) is None
    assert verified == [agents / "openai.yaml" if empty_agents else agents]


@pytest.mark.parametrize("kind", LINK_KINDS)
@pytest.mark.parametrize("leaf", [False, True])
def test_missing_policy_rejects_swap_during_parent_recheck(tmp_path, monkeypatch, kind, leaf):
    from skillbridge import library

    root = tmp_path.resolve()
    skill, outside = root / "demo", root / "other"
    skill.mkdir()
    outside.mkdir()
    parent = skill / "agents" if leaf else skill
    if leaf:
        parent.mkdir()
    require_link(kind, outside, root / "probe")
    original = library.is_link

    def swap_after_miss(path):
        try:
            return original(path)
        except FileNotFoundError:
            if path.parent == parent and not (root / "saved").exists():
                parent.rename(root / "saved")
                link_directory(kind, outside, parent)
            raise

    monkeypatch.setattr(library, "is_link", swap_after_miss)
    with pytest.raises(library.SkillError):
        library.policy_file(skill)
    assert (root / "saved").exists()


def test_missing_policy_rejects_disappearing_skill(tmp_path):
    from skillbridge import library

    with pytest.raises(library.SkillError):
        library.policy_file(tmp_path.resolve() / "gone")


@pytest.mark.parametrize("leaf", [False, True])
@pytest.mark.parametrize("kind", ["restricted", "invalid", "dangling"])
def test_policy_parent_restored_after_transient_miss(tmp_path, monkeypatch, leaf, kind):
    from skillbridge import library

    root = tmp_path.resolve()
    write_skill(root, "demo", manifest("demo"))
    skill = root / "demo"
    agents = skill / "agents"
    child = agents / "openai.yaml" if leaf else agents
    parent = child.parent
    if leaf:
        agents.mkdir()
    if kind == "restricted":
        agents.mkdir(exist_ok=True)
        (agents / "openai.yaml").write_text("policy: {allow_implicit_invocation: false}")
    elif kind == "invalid":
        if leaf:
            child.mkdir()
        else:
            child.write_text("not a directory")
    else:
        create_link_or_skip("symlink", lambda s, d: d.symlink_to(s, target_is_directory=not leaf),
                            root / "missing", child)

    original = library.is_link
    fired = []

    def transient(path):
        if path == child and not fired:
            fired.append(True)
            parent.rename(root / "parked")
            try:
                return original(path)
            finally:
                (root / "parked").rename(parent)
        return original(path)

    monkeypatch.setattr(library, "is_link", transient)
    [listing] = session_call([root], ("list_skills", {"compact": True}))
    assert fired
    assert listing["structuredContent"] == {"skills": [], "errors": []}


@pytest.mark.parametrize("leaf", [False, True])
def test_policy_appearing_after_miss_blocks_automatic_use(tmp_path, monkeypatch, leaf):
    from skillbridge import library

    skill = tmp_path.resolve()
    agents = skill / "agents"
    if leaf:
        agents.mkdir()
    original = library.is_link

    def appear(path):
        try:
            return original(path)
        except FileNotFoundError:
            agents.mkdir(exist_ok=True)
            (agents / "openai.yaml").write_text("policy: {allow_implicit_invocation: false}")
            raise

    monkeypatch.setattr(library, "is_link", appear)
    with pytest.raises(library.SkillError):
        library.policy_file(skill)
    assert (agents / "openai.yaml").exists()


@pytest.mark.skipif(not (hasattr(os, "O_PATH") or hasattr(os, "O_SEARCH")),
                    reason="Requires a search-only directory descriptor")
def test_policy_in_search_only_directory(tmp_path):
    from skillbridge import library

    skill = tmp_path.resolve()
    agents = skill / "agents"
    agents.mkdir()
    agents.chmod(0o100)
    try:
        assert library.policy_file(skill) is None
    finally:
        agents.chmod(0o700)


@pytest.mark.skipif(os.name != "nt", reason="Windows delete sharing")
@pytest.mark.parametrize("leaf", [False, True])
def test_windows_parent_pinned_during_absence_confirmation(tmp_path, monkeypatch, leaf):
    from skillbridge import library

    skill = tmp_path.resolve() / "demo"
    skill.mkdir()
    parent = skill / "agents" if leaf else skill
    if leaf:
        parent.mkdir()
    child = parent / ("openai.yaml" if leaf else "agents")
    parked = tmp_path.resolve() / "parked"
    original = library.file_attributes
    attempts = []

    def try_rename(path):
        if path == library.extended_path(child):
            attempts.append(path)
            with pytest.raises(PermissionError) as denied:
                parent.rename(parked)
            assert denied.value.winerror == 32
        return original(path)

    monkeypatch.setattr(library, "file_attributes", try_rename)
    assert library.policy_file(skill) is None
    assert attempts == [library.extended_path(child)]
    parent.rename(parked)  # Handle released after the check.
