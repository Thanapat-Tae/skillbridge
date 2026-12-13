"""Adversarial regressions: links swapped in after startup and concurrent filesystem races."""

import os
from pathlib import Path
import stat
import threading
import time
import traceback

import pytest

from test_server import create_link_or_skip, expect_error, expect_text, run_client


SECRET = "Private fixture"
LEGIT = "---\nname: example\ndescription: Legit\n---\nLegit body\n"
OTHER = "---\nname: other\ndescription: Legit\n---\n"
SAFE_ERRORS = {
    "Unauthorized path", "Skill not found", "SKILL.md not found", "Reference not found",
    "Could not access skill", "Could not access skill file", "Could not read skill file as UTF-8",
    "Could not list an authorized skill root",
    # Windows: the opened object's final path changed length while it was being read.
    "Could not verify opened path",
}
LINK_KINDS = ["symlink", *(["junction"] if os.name == "nt" else [])]


def link_directory(kind, target, link):
    if kind == "junction":
        from _winapi import CreateJunction
        CreateJunction(str(target), str(link))
    else:
        Path(link).symlink_to(target, target_is_directory=True)


def is_link(path):
    try:
        info = os.lstat(path)
    except FileNotFoundError:
        return False
    attributes = getattr(info, "st_file_attributes", 0)
    return stat.S_ISLNK(info.st_mode) or bool(attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT)


def unlink_directory(link):
    # Removes the link itself on both platforms, never the target's contents.
    os.rmdir(link) if os.name == "nt" else os.unlink(link)


def require_link(kind, target, probe):
    create_link_or_skip(kind, lambda s, d: link_directory(kind, s, d), target, probe)
    unlink_directory(probe)


def write_skill(skill, manifest, reference):
    (skill / "docs").mkdir(parents=True)
    (skill / "SKILL.md").write_bytes(manifest.encode())
    (skill / "docs" / "guide.txt").write_bytes(reference.encode())


@pytest.fixture
def homes(tmp_path):
    """A root nested under `home`, and an attacker tree shaped like it under `evil`."""
    tmp_path = tmp_path.resolve()
    home, evil = tmp_path / "home", tmp_path / "evil"
    write_skill(home / "skills" / "example", LEGIT, "Legit reference\n")
    write_skill(home / "skills" / "other", OTHER, "x\n")
    write_skill(evil / "skills" / "example",
                f"---\nname: example\ndescription: {SECRET}\n---\n", SECRET)
    (evil / "secret.txt").write_text(SECRET, encoding="utf-8")
    return tmp_path, home, evil


@pytest.mark.parametrize("kind", LINK_KINDS)
def test_root_ancestor_replaced_after_startup_is_rejected(homes, kind):
    tmp_path, home, evil = homes
    require_link(kind, evil, tmp_path / "probe")
    root = home / "skills"
    fallback = tmp_path / "fallback"
    write_skill(fallback / "other", OTHER, "x\n")

    async def checks(session):
        await expect_text(session, "load_skill", {"name": "example"}, LEGIT)
        home.rename(tmp_path / "home-old")
        link_directory(kind, evil, home)

        await expect_error(session, "load_skill", {"name": "example"}, "Unauthorized path")
        # Absent from the attacker tree: still refused, never resolved from the next root.
        await expect_error(session, "load_skill", {"name": "other"}, "Unauthorized path")
        await expect_error(session, "read_reference",
                           {"name": "example", "path": "docs/guide.txt"}, "Unauthorized path")
        await expect_error(session, "list_skills", {}, "Could not list an authorized skill root")

    run_client([root, fallback], checks)


@pytest.mark.parametrize("kind", LINK_KINDS)
def test_root_replaced_after_startup_is_rejected(homes, kind):
    tmp_path, home, evil = homes
    require_link(kind, evil, tmp_path / "probe")
    root = home / "skills"

    async def checks(session):
        await expect_text(session, "read_reference",
                          {"name": "example", "path": "docs/guide.txt"}, "Legit reference\n")
        root.rename(home / "skills-old")
        link_directory(kind, evil / "skills", root)

        await expect_error(session, "load_skill", {"name": "example"}, "Unauthorized path")
        await expect_error(session, "read_reference",
                           {"name": "example", "path": "docs/guide.txt"}, "Unauthorized path")
        await expect_error(session, "list_skills", {}, "Could not list an authorized skill root")

    run_client([root], checks)


@pytest.mark.parametrize("kind", LINK_KINDS)
def test_linked_skill_directories_are_omitted_from_catalog(homes, kind):
    tmp_path, home, evil = homes
    require_link(kind, evil, tmp_path / "probe")
    root = home / "skills"
    link_directory(kind, evil / "skills" / "example", root / "linked")

    async def checks(session):
        # Omitted like an explicit load would refuse them: neither listed nor reported.
        assert (await session.call_tool("list_skills", {})).structuredContent == {
            "skills": [{"name": n, "description": "Legit"} for n in ("example", "other")],
            "errors": [],
        }
        await expect_error(session, "load_skill", {"name": "linked"}, "Unauthorized path")

    run_client([root], checks)


# Windows refuses renames and replacements while the server holds a handle. Removing a
# junction the server has open only marks it delete-pending, and renaming onto that name
# fails with ERROR_ALREADY_EXISTS until the handle closes.
TRANSIENT = (PermissionError, FileExistsError) if os.name == "nt" else (PermissionError,)


def retry(step, stop):
    while not stop.is_set():
        try:
            step()
            return
        except TRANSIENT:
            time.sleep(0)


def race(roots, swap_in, swap_out, calls, rounds=60):
    """Flip between attacker and legitimate states while the client keeps calling tools."""
    stop, flips, failures = threading.Event(), [0], []

    def flip():
        try:
            while not stop.is_set():
                retry(swap_in, stop)
                retry(swap_out, stop)
                flips[0] += 1
        except BaseException:  # Surface thread failures in the test, with their traceback.
            failures.append(f"after {flips[0]} flips:\n{traceback.format_exc()}")

    async def checks(session):
        thread = threading.Thread(target=flip)
        thread.start()
        try:
            for _ in range(rounds):
                for tool, args, legit in calls:
                    result = await session.call_tool(tool, args)
                    assert SECRET not in str(result.content) + str(result.structuredContent)
                    if result.isError:
                        message = result.content[0].text
                        assert message.removeprefix(f"Error executing tool {tool}: ") \
                            in SAFE_ERRORS, message
                    elif tool == "list_skills":
                        # A scan that overlaps a swap may omit entries, never add foreign ones.
                        skills = result.structuredContent["skills"]
                        assert all(skill in legit for skill in skills), skills
                    elif tool == "inspect_skill":
                        # Likewise an inventory may omit files, never report foreign ones.
                        files = result.structuredContent["files"]
                        assert all(entry in legit for entry in files), files
                    else:
                        assert result.content[0].text == legit
        finally:
            stop.set()
            thread.join(timeout=30)
        assert not failures, "\n".join(failures)
        assert flips[0] > 0, "the race never flipped"

    try:
        run_client(roots, checks)
    finally:
        for _ in range(1000):  # Restore the legitimate state for cleanup.
            try:
                swap_out()
                break
            except TRANSIENT:
                time.sleep(0.001)


LOAD = ("load_skill", {"name": "example"}, LEGIT)
REFERENCE = ("read_reference", {"name": "example", "path": "docs/guide.txt"}, "Legit reference\n")
CATALOG = ("list_skills", {}, [{"name": n, "description": "Legit"} for n in ("example", "other")])


def manifest_swaps(manifest, make_link):
    staged = manifest.with_name("staged")

    def swap_in():
        if not is_link(staged):
            staged.unlink(missing_ok=True)
            make_link(staged)
        os.replace(staged, manifest)

    def swap_out():
        # Unlink first: writing through a staged link would overwrite the secret.
        staged.unlink(missing_ok=True)
        staged.write_bytes(LEGIT.encode())
        os.replace(staged, manifest)

    return swap_in, swap_out


def test_race_manifest_swapped_with_hard_link(homes):
    tmp_path, home, evil = homes
    create_link_or_skip("Hard-link", os.link, evil / "secret.txt", tmp_path / "probe")
    # A hard link carries no link attribute, so swap_in stages a fresh one on every flip.
    hard_link = lambda staged: os.link(evil / "secret.txt", staged)
    swaps = manifest_swaps(home / "skills" / "example" / "SKILL.md", hard_link)
    race([home / "skills"], *swaps, [LOAD, CATALOG])


def test_race_manifest_swapped_with_symlink(homes):
    tmp_path, home, evil = homes
    symlink = lambda staged: staged.symlink_to(evil / "secret.txt")
    create_link_or_skip("Symlink", lambda s, d: symlink(Path(d)), None, tmp_path / "probe")
    swap_in, swap_out = manifest_swaps(home / "skills" / "example" / "SKILL.md", symlink)
    race([home / "skills"], swap_in, swap_out, [LOAD, REFERENCE, CATALOG])


def directory_swaps(kind, directory, target):
    parked = directory.with_name(directory.name + "-parked")

    def swap_in():
        if not parked.exists():
            directory.rename(parked)
        if not is_link(directory):
            link_directory(kind, target, directory)

    def swap_out():
        if is_link(directory):
            unlink_directory(directory)
        if parked.exists():
            parked.rename(directory)

    return swap_in, swap_out


@pytest.mark.parametrize("kind", LINK_KINDS)
def test_race_skill_directory_swapped_with_link(homes, kind):
    tmp_path, home, evil = homes
    require_link(kind, evil, tmp_path / "probe")
    swaps = directory_swaps(kind, home / "skills" / "example", evil / "skills" / "example")
    race([home / "skills"], *swaps, [LOAD, REFERENCE, CATALOG])


@pytest.mark.parametrize("kind", LINK_KINDS)
def test_race_reference_directory_swapped_with_link(homes, kind):
    tmp_path, home, evil = homes
    require_link(kind, evil, tmp_path / "probe")
    swaps = directory_swaps(kind, home / "skills" / "example" / "docs",
                            evil / "skills" / "example" / "docs")
    race([home / "skills"], *swaps, [REFERENCE, LOAD])


@pytest.mark.parametrize("kind", LINK_KINDS)
def test_race_root_ancestor_swapped_with_link(homes, kind):
    tmp_path, home, evil = homes
    require_link(kind, evil, tmp_path / "probe")
    race([home / "skills"], *directory_swaps(kind, home, evil), [LOAD, REFERENCE, CATALOG])


# inspect_skill (plan v0.3.0, section 11) ------------------------------------------------

CANARY = "OUTSIDE-CANARY"
GUIDE = {"path": "docs/guide.txt", "kind": "other", "size_bytes": 16, "within_read_limit": True}
# Mid-swap the legitimate docs directory really is at docs-parked/; the attacker's guide.txt
# is 15 bytes, so a foreign entry never matches either legitimate state.
INSPECT = ("inspect_skill", {"name": "example"}, [GUIDE, {**GUIDE, "path": "docs-parked/guide.txt"}])


@pytest.mark.parametrize("kind", LINK_KINDS)
@pytest.mark.parametrize("swapped", ["skill", "docs"])
def test_race_inspection_while_directories_are_swapped_with_links(homes, kind, swapped):
    tmp_path, home, evil = homes
    require_link(kind, evil, tmp_path / "probe")
    relative = Path("skills/example") / ("docs" if swapped == "docs" else "")
    race([home / "skills"], *directory_swaps(kind, home / relative, evil / relative), [INSPECT, LOAD])


@pytest.mark.parametrize("kind", LINK_KINDS)
def test_inventory_omits_linked_and_hard_linked_entries(homes, kind):
    from test_catalog_authorization import session_call

    tmp_path, home, evil = homes
    require_link(kind, evil, tmp_path / "probe")
    outside = evil / "canaries"
    outside.mkdir()
    (outside / f"{CANARY}-in-dir.txt").write_bytes(b"x" * 4242)
    (outside / f"{CANARY}.txt").write_bytes(b"y" * 4343)
    docs = home / "skills" / "example" / "docs"
    link_directory(kind, outside, docs / "linked-dir")
    create_link_or_skip("Hard-link", os.link, outside / f"{CANARY}.txt", docs / "hard-link.txt")
    try:
        (docs / "linked-file.txt").symlink_to(outside / f"{CANARY}.txt")
    except OSError:
        pass  # Symlink privilege is optional here; the directory and hard links still run.

    [result] = session_call([home / "skills"], ("inspect_skill", {"name": "example"}))

    assert result["structuredContent"]["files"] == [GUIDE]
    flattened = str(result)
    for leak in (CANARY, "4242", "4343", "linked-dir", "hard-link", str(tmp_path)):
        assert leak not in flattened, leak


def test_inventory_bounds_work_on_an_oversized_directory(homes, monkeypatch):
    from test_catalog_authorization import session_call

    _, home, _ = homes
    crowded = home / "skills" / "example" / "crowded"
    crowded.mkdir()
    for index in range(10_050):
        (crowded / f"f{index:05d}.txt").write_bytes(b"")

    yielded, real = [0], os.scandir

    class Counting:
        def __init__(self, entries):
            self.entries = entries

        def __iter__(self):
            return self

        def __next__(self):
            entry = next(self.entries)
            yielded[0] += 1
            return entry

        def __enter__(self):
            return self

        def __exit__(self, *details):
            self.entries.close()

        def close(self):
            self.entries.close()

    monkeypatch.setattr(os, "scandir", lambda *args, **kwargs: Counting(real(*args, **kwargs)))
    start = time.perf_counter()
    [result] = session_call([home / "skills"], ("inspect_skill", {"name": "example"}))
    elapsed = time.perf_counter() - start

    structured = result["structuredContent"]
    assert structured["truncated"] is True
    assert len(structured["files"]) <= 128
    # 512 entries examined, plus at most one read to learn that more remain.
    assert yielded[0] <= 513, yielded[0]
    assert elapsed < 10, elapsed


def test_inventory_omits_names_that_are_not_valid_unicode(homes):
    from test_catalog_authorization import session_call

    _, home, _ = homes
    docs = home / "skills" / "example" / "docs"
    try:
        if os.name == "nt":
            (docs / "bad\udcff.txt").write_bytes(b"x")
        else:
            with open(os.path.join(os.fsencode(docs), b"bad\xff.txt"), "wb") as stream:
                stream.write(b"x")
    except (OSError, UnicodeError) as error:
        pytest.skip(f"cannot create an invalid filename here: {error}")

    [result] = session_call([home / "skills"], ("inspect_skill", {"name": "example"}))
    assert result["structuredContent"]["files"] == [GUIDE]


@pytest.mark.skipif(not hasattr(os, "mkfifo"), reason="FIFOs need POSIX")
def test_inventory_omits_nonregular_files(homes):
    from test_catalog_authorization import session_call

    _, home, _ = homes
    os.mkfifo(home / "skills" / "example" / "docs" / "pipe")
    [result] = session_call([home / "skills"], ("inspect_skill", {"name": "example"}))
    assert result["structuredContent"]["files"] == [GUIDE]
