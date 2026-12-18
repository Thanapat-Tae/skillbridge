import asyncio
import errno
import os
from pathlib import Path
import subprocess
import sys

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from mcp.types import TextContent
import pytest


@pytest.fixture
def library(tmp_path):
    tmp_path = tmp_path.resolve()
    first = tmp_path / "first"
    skill = first / "example"
    (skill / "docs").mkdir(parents=True)
    (skill / "SKILL.md").write_bytes(b"# Synthetic skill\r\n\r\nKeep this newline.\r\n")
    (skill / "docs" / "guide.txt").write_bytes("Reference café\n".encode("utf-8"))

    second = tmp_path / "second"
    (second / "example").mkdir(parents=True)
    (second / "example" / "SKILL.md").write_text("Shadowed skill", encoding="utf-8")
    (second / "second-skill").mkdir()
    (second / "second-skill" / "SKILL.md").write_text("Second root", encoding="utf-8")
    (first / "Mixed-Case").mkdir()
    (first / "Mixed-Case" / "SKILL.md").write_text("Wrong case", encoding="utf-8")
    (first / "incomplete").mkdir()
    (first / "incomplete" / "guide.txt").write_text("Orphan reference", encoding="utf-8")

    outside = tmp_path / "outside"
    (outside / "private-skill").mkdir(parents=True)
    (outside / "private-skill" / "SKILL.md").write_text("---\nname: linked-skill\ndescription: Private fixture\n---\n", encoding="utf-8")
    (outside / "secret.txt").write_text("---\nname: linked-manifest\ndescription: Private fixture\n---\n", encoding="utf-8")
    return first, second, outside


def server_args(env):
    """Select the same package as the test process, including installed-wheel runs."""
    import skillbridge

    source = Path(__file__).resolve().parents[1] / "src"
    if Path(skillbridge.__file__).resolve().parents[1] == source:
        env["PYTHONPATH"] = str(source)
        return ["-B", "-m", "skillbridge"]
    env.pop("PYTHONPATH", None)
    return ["-I", "-B", "-m", "skillbridge"]


def run_client(roots, checks, *, expected_instructions=()):
    env = {"SKILLBRIDGE_ROOTS": os.pathsep.join(map(str, roots))}
    parameters = StdioServerParameters(command=sys.executable, args=server_args(env), env=env)

    async def run():
        async with stdio_client(parameters) as streams:
            async with ClientSession(*streams) as session:
                initialization = await session.initialize()
                for instruction in expected_instructions:
                    assert instruction in (initialization.instructions or "")
                await checks(session)

    asyncio.run(asyncio.wait_for(run(), timeout=20))


async def expect_text(session, tool, args, expected):
    result = await session.call_tool(tool, args)
    assert not result.isError, result.content
    assert len(result.content) == 1
    assert isinstance(result.content[0], TextContent)
    assert result.content[0].text == expected


async def expect_error(session, tool, args, message):
    result = await session.call_tool(tool, args)
    assert result.isError
    assert isinstance(result.content[0], TextContent)
    assert message in result.content[0].text
    assert "Private fixture" not in result.content[0].text


def test_stdio_tool_contract_and_retrieval(library):
    first, second, _ = library

    async def checks(session):
        tools = {tool.name: tool for tool in (await session.list_tools()).tools}
        assert set(tools) == {"load_skill", "read_reference", "list_skills", "inspect_skill", "search_skills"}
        assert tools["list_skills"].annotations.readOnlyHint is True
        listing = tools["list_skills"].inputSchema
        assert set(listing["properties"]) == {"compact"}
        assert not listing.get("required")
        assert listing["properties"]["compact"]["type"] == "boolean"
        assert listing["properties"]["compact"]["default"] is False
        assert "conversation or task" in tools["list_skills"].description
        assert "agent policy" in tools["list_skills"].description
        assert "explicitly named or automatically selected" in tools["load_skill"].description
        assert "when the loaded skill needs it" in tools["read_reference"].description
        for name, required in (("load_skill", ["name"]), ("read_reference", ["name", "path"])):
            assert tools[name].annotations.readOnlyHint is True
            assert tools[name].inputSchema["required"] == required

        await expect_text(session, "load_skill", {"name": "example"},
                          "# Synthetic skill\r\n\r\nKeep this newline.\r\n")
        await expect_text(session, "load_skill", {"name": "second-skill"}, "Second root")
        for path in ["docs/guide.txt", r"docs\guide.txt"]:
            await expect_text(session, "read_reference", {"name": "example", "path": path},
                              "Reference café\n")

    run_client(
        [first, second],
        checks,
        expected_instructions=(
            "`/skillbridge` as a chat convention",
            "`/skillbridge <task>`",
            "`/skillbridge <skill-name> [task]`",
            "continue without a skill if none is relevant",
            "Load only selected skills",
            "supporting file needed by the loaded instructions",
        ),
    )


def test_missing_invalid_and_unauthorized_requests(library):
    first, second, outside = library

    async def checks(session):
        for name in ["exam", "examples", "missing", "mixed-case", "private-skill"]:
            await expect_error(session, "load_skill", {"name": name}, "Skill not found")
        await expect_error(session, "load_skill", {"name": "incomplete"}, "SKILL.md not found")
        await expect_error(session, "read_reference", {"name": "incomplete", "path": "guide.txt"},
                           "SKILL.md not found")
        for name in ["", "../outside", "Example", "example\n", "example/sub", "example.txt", "é"]:
            await expect_error(session, "load_skill", {"name": name}, "Invalid skill name")
            await expect_error(session, "read_reference", {"name": name, "path": "SKILL.md"},
                               "Invalid skill name")
        for path in ["absent.txt", "docs"]:
            await expect_error(session, "read_reference", {"name": "example", "path": path},
                               "Reference not found")
        for path in [
            "", ".", "..", "../second-skill/SKILL.md", "docs/../SKILL.md",
            r"..\..\outside\secret.txt", "/secret.txt", r"\secret.txt", "C:/secret.txt",
            "C:secret.txt", r"\\host\share\secret.txt", r"\\?\C:\secret.txt",
            "SKILL.md:stream", "docs/.. /SKILL.md", "NUL.txt", "bad\x00file",
            str(outside / "secret.txt"),
        ]:
            await expect_error(session, "read_reference", {"name": "example", "path": path},
                               "Invalid reference path")

    run_client([first, second], checks)


def test_symlink_escape_is_rejected(library):
    first, _, outside = library
    try:
        (first / "example" / "linked-file.txt").symlink_to(outside / "secret.txt")
    except OSError as error:
        if os.name == "nt" and error.winerror == 1314:
            pytest.skip("Windows does not grant this process symlink creation privileges")
        raise
    (first / "linked-skill").symlink_to(outside / "private-skill", target_is_directory=True)
    (first / "example" / "linked-dir").symlink_to(outside, target_is_directory=True)
    (first / "example" / "internal-link").symlink_to(first / "example" / "SKILL.md")
    (first / "linked-manifest").mkdir()
    (first / "linked-manifest" / "SKILL.md").symlink_to(outside / "secret.txt")

    async def checks(session):
        await expect_error(session, "load_skill", {"name": "linked-skill"}, "Unauthorized path")
        await expect_error(session, "load_skill", {"name": "linked-manifest"}, "Unauthorized path")
        for path in ["linked-file.txt", "linked-dir/secret.txt", "internal-link"]:
            await expect_error(session, "read_reference", {"name": "example", "path": path},
                               "Unauthorized path")

        catalog = await get_catalog(session)
        assert "Private fixture" not in str(catalog)
        assert catalog["skills"] == []

    run_client([first], checks)


def test_reference_dot_segments_are_rejected_without_blocking_interior_dots(library):
    first, _, _ = library
    skill = first / "example"
    hidden = [".env", ".git/config", "docs/.hidden.md", ".github/workflows/ci.yml"]
    visible = ["docs/v1.2/notes.md", "rules/a.b.md"]
    for path in hidden + visible:
        target = skill / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(b"Synthetic reference\n")

    async def checks(session):
        for path in [*hidden, r"docs\.hidden.md", "docs/guide.txt.", "docs/guide.txt "]:
            await expect_error(session, "read_reference", {"name": "example", "path": path},
                               "Invalid reference path")
        for path in ["docs/guide.txt", r"docs\guide.txt"]:
            await expect_text(session, "read_reference", {"name": "example", "path": path},
                              "Reference café\n")
        for path in visible:
            await expect_text(session, "read_reference", {"name": "example", "path": path},
                              "Synthetic reference\n")

    run_client([first], checks)


def create_link_or_skip(kind, create, source, destination):
    try:
        create(source, destination)
    except OSError as error:
        winerror = getattr(error, "winerror", None)
        if winerror is not None:
            # Invalid function, access denied, not supported, privilege not held.
            blocked = winerror in {1, 5, 50, 1314}
        else:
            blocked = error.errno in {
                errno.EACCES, errno.EPERM, errno.ENOSYS, errno.ENOTSUP, errno.EOPNOTSUPP,
            }
        if blocked:
            pytest.skip(f"{kind} fixture creation is unavailable: {error}")
        raise


@pytest.mark.skipif(os.name != "nt", reason="Windows junctions")
def test_windows_junction_escape_is_rejected(library):
    # Use Win32 error codes instead of parsing localized mklink output.
    from _winapi import CreateJunction

    first, _, outside = library
    replacement = first.with_name("replacement-root")
    for target, link in [
        (outside / "private-skill", first / "linked-skill"),
        (outside, first / "example" / "linked-dir"),
        (outside, replacement),
    ]:
        create_link_or_skip("Junction", CreateJunction, str(target), str(link))

    async def checks(session):
        await expect_error(session, "load_skill", {"name": "linked-skill"}, "Unauthorized path")
        await expect_error(session, "read_reference",
                           {"name": "example", "path": "linked-dir/secret.txt"}, "Unauthorized path")

        catalog = await get_catalog(session)
        assert "Private fixture" not in str(catalog)
        assert catalog["skills"] == []

        first.rename(first.with_name("original-root"))
        replacement.rename(first)
        await expect_error(session, "list_skills", {}, "Could not list an authorized skill root")

    run_client([first], checks)


def test_hard_link_escape_is_rejected(library):
    first, _, outside = library
    source = outside / "secret.txt"
    create_link_or_skip("Hard-link", os.link, source, first / "example" / "hard-link.txt")
    (first / "linked-manifest").mkdir()
    create_link_or_skip("Hard-link", os.link, source, first / "linked-manifest" / "SKILL.md")

    (first / "linked-manifest" / "guide.txt").write_bytes(b"Otherwise readable")

    async def checks(session):
        await expect_error(session, "read_reference",
                           {"name": "linked-manifest", "path": "guide.txt"}, "Unauthorized path")
        await expect_error(session, "read_reference",
                           {"name": "example", "path": "hard-link.txt"}, "Unauthorized path")

        catalog = await get_catalog(session)
        assert "Private fixture" not in str(catalog)
        assert catalog["skills"] == []
        assert {"name": "linked-manifest", "error": "Unauthorized path"} in catalog["errors"]

    run_client([first], checks)


def test_missing_configuration_fails_on_startup():
    env = os.environ.copy()
    env.pop("SKILLBRIDGE_ROOTS", None)
    result = subprocess.run([sys.executable, *server_args(env)], env=env, input="",
                            capture_output=True, text=True, timeout=10)
    assert result.returncode != 0
    assert result.stdout == ""
    assert "Set SKILLBRIDGE_ROOTS" in result.stderr


async def get_catalog(session):
    result = await session.call_tool("list_skills", {})
    assert not result.isError, result.content
    return result.structuredContent


def write_manifest(root, directory, content):
    skill = root / directory
    skill.mkdir(parents=True, exist_ok=True)
    (skill / "SKILL.md").write_bytes(content.encode("utf-8"))


def test_list_skills_extracts_metadata_in_name_order_with_root_precedence(tmp_path):
    tmp_path = tmp_path.resolve()
    first, second = tmp_path / "first", tmp_path / "second"
    write_manifest(first, "zebra", "---\r\nname: zebra\r\ndescription: >-\r\n"
                   "  A folded\r\n  description.\r\nextra: ignored\r\n---\r\nPrivate body")
    write_manifest(first, "shared", "---\nname: shared\ndescription: First root\n---")
    write_manifest(second, "shared", "---\nname: shared\ndescription: Second root\n---")
    write_manifest(second, "alpha", "\ufeff---\nname: alpha\ndescription: 'A: café'\n---\n")
    write_manifest(first, "Invalid", "---\nname: invalid\ndescription: Wrong case\n---")
    (first / "ordinary-file").touch()

    async def checks(session):
        expected = {
            "skills": [
                {"name": "alpha", "description": "A: café"},
                {"name": "shared", "description": "First root"},
                {"name": "zebra", "description": "A folded description."},
            ],
            "errors": [],
        }
        assert await get_catalog(session) == expected
        assert await get_catalog(session) == expected

    run_client([first, second], checks)


def test_list_skills_isolates_invalid_yaml_escapes_to_their_skill(tmp_path):
    # PyYAML raises ValueError, not YAMLError, for an escape beyond U+10FFFF. It used to fail
    # the whole catalog with the raw parser message.
    root = tmp_path.resolve() / "skills"
    write_manifest(root, "alpha", "---\nname: alpha\ndescription: First\n---\n")
    write_manifest(root, "bad-escape", '---\nname: bad-escape\ndescription: "\\U00110000"\n---\n')
    write_manifest(root, "zeta", "---\nname: zeta\ndescription: \"\\U0010FFFF ok\"\n---\n")

    async def checks(session):
        result = await session.call_tool("list_skills", {})
        assert not result.isError
        assert "chr()" not in str(result.structuredContent)
        assert result.structuredContent == {
            "skills": [
                {"name": "alpha", "description": "First"},
                {"name": "zeta", "description": "\U0010FFFF ok"},
            ],
            "errors": [{"name": "bad-escape", "error": "Malformed frontmatter"}],
        }

    run_client([root], checks)


def test_list_skills_isolates_unencodable_unicode_and_keeps_valid_unicode(tmp_path):
    # YAML escapes can produce lone surrogates, which made the whole response unserializable.
    root = tmp_path.resolve() / "skills"
    write_manifest(root, "lone", '---\nname: lone\ndescription: "bad \\uD800 here"\n---\n')
    write_manifest(root, "paired", '---\nname: paired\ndescription: "\\uD83D\\uDE00"\n---\n')
    write_manifest(root, "literal", "---\nname: literal\ndescription: Caf\u00e9 \U0001F600 \u4e2d\n---\n")
    write_manifest(root, "escaped", '---\nname: escaped\ndescription: "\\U0001F600 \\u00e9"\n---\n')

    async def checks(session):
        result = await session.call_tool("list_skills", {})
        assert not result.isError
        assert result.structuredContent == {
            "skills": [
                {"name": "escaped", "description": "\U0001F600 \u00e9"},
                {"name": "literal", "description": "Caf\u00e9 \U0001F600 \u4e2d"},
            ],
            "errors": [
                {"name": "lone", "error": "Malformed frontmatter"},
                {"name": "paired", "error": "Malformed frontmatter"},
            ],
        }
        inspected = await session.call_tool("inspect_skill", {"name": "lone"})
        assert inspected.structuredContent["warnings"] == ["Invalid skill metadata: Malformed frontmatter"]

    run_client([root], checks)


def test_validation_errors_are_bounded_for_every_tool(library):
    huge = "k" * 200_000

    async def checks(session):
        for arguments in [
            {"name": "example", **{f"k{index}": index for index in range(5000)}},
            {"name": "example", huge: 1},
            {"name": ["a" * 1000] * 200, "extra": huge},
        ]:
            result = await session.call_tool("inspect_skill", arguments)
            assert result.isError and len(result.content[0].text) < 1024
            assert "Extra inputs are not permitted" in result.content[0].text
        for tool, arguments in [
            ("load_skill", {"name": [huge] * 50}),
            ("read_reference", {"name": {huge: huge}, "path": [huge]}),
            ("inspect_skill", {"name": [huge] * 50}),
        ]:
            result = await session.call_tool(tool, arguments)
            assert result.isError and len(result.content[0].text) < 1024
        # Legacy tools still ignore unknown arguments.
        assert not (await session.call_tool("load_skill", {"name": "example", huge: 1})).isError

    run_client(library, checks)


def test_list_skills_reports_metadata_errors_without_falling_back(tmp_path):
    tmp_path = tmp_path.resolve()
    first, second = tmp_path / "first", tmp_path / "second"
    write_manifest(first, "bad-yaml", "---\nname: bad-yaml\ndescription: [secret\n---\n")
    write_manifest(first, "duplicate", "---\nname: duplicate\ndescription: one\ndescription: two\n---")
    write_manifest(first, "mismatch", "---\nname: different\ndescription: Some text\n---")
    write_manifest(first, "no-description", "---\nname: no-description\n---")
    write_manifest(first, "no-header", "# Instructions only")
    write_manifest(first, "no-name", "---\ndescription: Some text\n---")
    write_manifest(first, "no-terminator", "---\nname: no-terminator\ndescription: Some text")
    write_manifest(first, "wrong-type", "---\nname: wrong-type\ndescription: [a, b]\n---")
    write_manifest(second, "bad-yaml", "---\nname: bad-yaml\ndescription: Shadowed\n---")
    (first / "missing-file").mkdir()

    async def checks(session):
        assert await get_catalog(session) == {
            "skills": [],
            "errors": [
                {"name": "bad-yaml", "error": "Malformed frontmatter"},
                {"name": "duplicate", "error": "Duplicate frontmatter description"},
                {"name": "mismatch", "error": "Frontmatter name must match the skill directory"},
                {"name": "missing-file", "error": "SKILL.md not found"},
                {"name": "no-description", "error": "Missing frontmatter description"},
                {"name": "no-header", "error": "Missing frontmatter"},
                {"name": "no-name", "error": "Missing frontmatter name"},
                {"name": "no-terminator", "error": "Unterminated frontmatter"},
                {"name": "wrong-type", "error": "Frontmatter description must be a non-empty string"},
            ],
        }

    run_client([first, second], checks)


def test_file_size_limit_accepts_exactly_256_kib(tmp_path):
    root = tmp_path.resolve()
    max_bytes = 256 * 1024
    header = "---\nname: boundary\ndescription: Boundary fixture\n---\n"
    manifest = header + "x" * (max_bytes - len(header.encode("utf-8")))
    reference = "\u00e9" * (max_bytes // 2)
    write_manifest(root, "boundary", manifest)
    (root / "boundary" / "ref.txt").write_bytes(reference.encode("utf-8"))

    async def checks(session):
        await expect_text(session, "load_skill", {"name": "boundary"}, manifest)
        await expect_text(session, "read_reference", {"name": "boundary", "path": "ref.txt"},
                          reference)
        assert await get_catalog(session) == {
            "skills": [{"name": "boundary", "description": "Boundary fixture"}],
            "errors": [],
        }

    run_client([root], checks)


def test_file_size_limit_rejects_one_byte_over_256_kib(tmp_path):
    root = tmp_path.resolve()
    max_bytes = 256 * 1024
    header = "---\nname: oversized\ndescription: Catalog must not return this\n---\n"
    manifest = header + "x" * (max_bytes + 1 - len(header.encode("utf-8")))
    write_manifest(root, "oversized", manifest)
    write_manifest(root, "normal", "# Normal skill\n")
    reference = "\u00e9" * (max_bytes // 2) + "x"
    (root / "normal" / "ref.txt").write_bytes(reference.encode("utf-8"))

    async def checks(session):
        await expect_error(session, "load_skill", {"name": "oversized"}, "File too large")
        await expect_error(session, "read_reference", {"name": "normal", "path": "ref.txt"},
                           "File too large")
        assert await get_catalog(session) == {
            "skills": [],
            "errors": [
                {"name": "normal", "error": "Missing frontmatter"},
                {"name": "oversized", "error": "File too large"},
            ],
        }

    run_client([root], checks)


def catalog_manifest(name, description, *flag_values):
    flags = "".join(f"disable-model-invocation: {value}\n" for value in flag_values)
    return f"---\nname: {name}\ndescription: {description}\n{flags}---\nSynthetic skill body.\n"


def test_manual_only_skills_are_omitted_but_explicitly_retrievable(tmp_path):
    root = tmp_path.resolve()
    manifest = catalog_manifest("manual", "Manual café", "true").replace("\n", "\r\n")
    write_manifest(root, "manual", manifest)
    (root / "manual" / "docs").mkdir()
    (root / "manual" / "docs" / "guide.txt").write_bytes(b"Manual reference\r\n")
    for name, flags in (
        ("manual-title", ("True",)),
        ("manual-upper", ("TRUE",)),
        ("listed-absent", ()),
        ("listed-lower", ("false",)),
        ("listed-title", ("False",)),
        ("listed-upper", ("FALSE",)),
    ):
        write_manifest(root, name, catalog_manifest(name, "Synthetic description", *flags))

    async def checks(session):
        await expect_text(session, "load_skill", {"name": "manual"}, manifest)
        await expect_text(session, "read_reference", {"name": "manual", "path": "docs/guide.txt"},
                          "Manual reference\r\n")
        assert await get_catalog(session) == {
            "skills": [
                {"name": name, "description": "Synthetic description"}
                for name in ("listed-absent", "listed-lower", "listed-title", "listed-upper")
            ],
            "errors": [],
        }

    run_client([root], checks)


def test_invalid_manual_only_flags_and_duplicate_key_are_catalog_errors(tmp_path):
    root = tmp_path.resolve()
    bad_values = {
        "flag-block": "!!bool |-\n  true",
        "flag-list": "[true]",
        "flag-map": "{a: b}",
        "flag-mixed": "TrUe",
        "flag-null": "~",
        "flag-number": "1",
        "flag-on": "on",
        "flag-quoted": '"true"',
        "flag-tagged-false": '!!bool "false"',
        "flag-tagged-true": '!!bool "true"',
        "flag-yes": "yes",
    }
    for name, value in bad_values.items():
        write_manifest(root, name, catalog_manifest(name, "Omit this description", value))
    write_manifest(root, "zz-duplicate",
                   catalog_manifest("zz-duplicate", "Omit this description", "false", "true"))

    async def checks(session):
        assert await get_catalog(session) == {
            "skills": [],
            "errors": [
                {"name": name, "error": "Frontmatter disable-model-invocation must be true or false"}
                for name in sorted(bad_values)
            ] + [{"name": "zz-duplicate", "error": "Duplicate frontmatter disable-model-invocation"}],
        }

    run_client([root], checks)


def test_manual_only_flags_follow_root_precedence_before_filtering(tmp_path):
    first, second = (tmp_path.resolve() / name for name in ("first", "second"))
    manual = catalog_manifest("manual-wins", "First manual skill", "true")
    write_manifest(first, "zeta", catalog_manifest("zeta", "First root only"))
    write_manifest(first, "manual-wins", manual)
    write_manifest(first, "normal-wins", catalog_manifest("normal-wins", "First root description"))
    write_manifest(second, "normal-wins",
                   catalog_manifest("normal-wins", "Shadowed manual skill", "true"))
    write_manifest(second, "manual-wins", catalog_manifest("manual-wins", "Must not fall back"))
    write_manifest(second, "alpha", catalog_manifest("alpha", "Second root only"))

    async def checks(session):
        assert await get_catalog(session) == {
            "skills": [
                {"name": "alpha", "description": "Second root only"},
                {"name": "normal-wins", "description": "First root description"},
                {"name": "zeta", "description": "First root only"},
            ],
            "errors": [],
        }
        await expect_text(session, "load_skill", {"name": "manual-wins"}, manual)

    run_client([first, second], checks)


def test_initialization_describes_explicit_manual_only_requests(tmp_path):
    async def checks(session):
        assert await get_catalog(session) == {"skills": [], "errors": []}

    run_client(
        [tmp_path.resolve()],
        checks,
        expected_instructions=(
            "use `search_skills(query)`",
            "Use full descriptions only for names returned by compact discovery",
            "Skills marked manual-only in frontmatter are omitted from list_skills(). Call "
            "load_skill(name) for one only when the user explicitly asks to use that skill by its exact "
            'name, for example /skillbridge <name> … or "use the <name> skill". A name that is only '
            "mentioned is not a request. Never select a manual-only skill automatically.",
        ),
    )


def test_stdio_exposes_exactly_five_read_only_tools_including_inspect_skill(library):
    first, second, _ = library

    async def checks(session):
        tools = {tool.name: tool for tool in (await session.list_tools()).tools}
        assert set(tools) == {"load_skill", "read_reference", "list_skills", "inspect_skill", "search_skills"}
        assert all(tool.annotations.readOnlyHint is True for tool in tools.values())
        inspect = tools["inspect_skill"]
        schema = inspect.inputSchema
        assert schema["type"] == "object" and schema["required"] == ["name"]
        assert schema["additionalProperties"] is False
        assert set(schema["properties"]) == {"name"}
        assert {key: schema["properties"]["name"][key] for key in ("type", "pattern")} == {
            "type": "string", "pattern": "^[a-z0-9][a-z0-9-]*$",
        }
        # The three legacy tools keep their contracts, including ignoring unknown arguments.
        assert "additionalProperties" not in tools["load_skill"].inputSchema
        await expect_text(session, "load_skill", {"name": "example", "path": "x"},
                          "# Synthetic skill\r\n\r\nKeep this newline.\r\n")
        assert "without executing anything" in inspect.description
        assert set(inspect.outputSchema["properties"]) == {
            "name", "invocation", "files", "companions", "requirements", "truncated", "warnings",
        }
        result = await session.call_tool("inspect_skill", {"name": "example"})
        assert not result.isError, result.content
        assert result.structuredContent["files"] == [
            {"path": "docs/guide.txt", "kind": "other", "size_bytes": 16, "within_read_limit": True},
        ]
        await expect_error(session, "inspect_skill", {"name": "missing"}, "Skill not found")
        # Unknown and malformed arguments are rejected; the advertised pattern is enforced by
        # the same check load_skill uses, including a final newline that $ would allow.
        for arguments, message in [
            ({"name": "example", "path": "docs/guide.txt"}, "Extra inputs are not permitted"),
            ({"name": "example", "recursive": True}, "Extra inputs are not permitted"),
            ({"name": "Example"}, "Invalid skill name"),
            ({"name": "../outside"}, "Invalid skill name"),
            ({"name": "example\n"}, "Invalid skill name"),
            ({}, "Field required"),
            ({"name": 7}, "Input should be a valid string"),
        ]:
            await expect_error(session, "inspect_skill", arguments, message)

    run_client([first, second], checks)


def test_stdio_inspect_skill_response_fits_64_kib_on_the_wire(tmp_path):
    """The complete JSON-RPC response, as sent, stays within the 64 KiB budget."""
    import json

    root = tmp_path.resolve() / "skills"
    references = root / "wide" / "references"
    references.mkdir(parents=True)
    (root / "wide" / "SKILL.md").write_bytes(b"---\nname: wide\ndescription: Wide\n---\n")
    wide = "\u00e9" * 90
    for index in range(128):
        (references / f"{wide}{index:03d}.md").write_bytes(b"x")
    environment = {**os.environ, "SKILLBRIDGE_ROOTS": str(root)}
    process = subprocess.Popen([sys.executable, *server_args(environment)], stdin=subprocess.PIPE,
                               stdout=subprocess.PIPE, env=environment)
    try:
        def send(message):
            process.stdin.write(json.dumps(message).encode() + b"\n")
            process.stdin.flush()

        send({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {
            "protocolVersion": "2025-06-18", "capabilities": {},
            "clientInfo": {"name": "test", "version": "0"}}})
        process.stdout.readline()
        send({"jsonrpc": "2.0", "method": "notifications/initialized"})
        send({"jsonrpc": "2.0", "id": 2, "method": "tools/call",
              "params": {"name": "inspect_skill", "arguments": {"name": "wide"}}})
        line = process.stdout.readline()
    finally:
        process.kill()
        process.wait()
    response = json.loads(line)["result"]
    assert len(json.dumps(response, ensure_ascii=False, separators=(",", ":")).encode()) <= 64 * 1024
    assert len(line) <= 64 * 1024 + 64, len(line)
    structured = response["structuredContent"]
    assert 0 < len(structured["files"]) < 128 and structured["truncated"] is True
    assert structured["warnings"] == ["Result exceeds 64 KiB; files were omitted"]


def test_compact_discovery_stdio(tmp_path):
    first, second = tmp_path.resolve() / "a", tmp_path.resolve() / "b"
    long = "ก" * 78 + "🙂" + "ab"
    for name, description in (("alpha", long), ("exact", "é" * 80), ("short", "Brief")):
        write_manifest(first, name, catalog_manifest(name, description))
    write_manifest(first, "manual", catalog_manifest("manual", "Hidden", "true"))
    write_manifest(second, "manual", catalog_manifest("manual", "Shadow"))
    write_manifest(first, "bad", "no metadata")
    for name, policy in (("restricted", "false"), ("ambiguous", "maybe"), ("allowed", "true")):
        write_manifest(first, name, catalog_manifest(name, "Policy"))
        agents = first / name / "agents"
        agents.mkdir()
        (agents / "openai.yaml").write_text(
            f"policy:\n  allow_implicit_invocation: {policy}\n", encoding="utf-8"
        )

    async def checks(session):
        import json
        full = await session.call_tool("list_skills", {})
        compact = await session.call_tool("list_skills", {"compact": True})
        assert not compact.isError
        data = compact.structuredContent
        assert json.loads(compact.content[0].text) == data
        assert data["skills"] == [
            {"name": "allowed", "description": "Policy"},
            {"name": "alpha", "description": long[:79] + "…"},
            {"name": "exact", "description": "é" * 80},
            {"name": "short", "description": "Brief"},
        ]
        assert data["errors"] == full.structuredContent["errors"]
        assert [e["name"] for e in data["errors"]] == ["bad"]
        assert full.structuredContent["skills"][1]["description"] == long
        again = await session.call_tool("list_skills", {"compact": False})
        assert again.structuredContent == full.structuredContent
        invalid = await session.call_tool("list_skills", {"compact": "maybe"})
        assert invalid.isError

    run_client([first, second], checks)


def test_discovery_instructions_do_not_route_to_legacy_catalog_first():
    from skillbridge.__main__ import INSTRUCTIONS

    assert "For `/skillbridge`, call `list_skills()`" not in INSTRUCTIONS
    assert INSTRUCTIONS.index("search_skills(query)") < INSTRUCTIONS.index("list_skills(compact=true)") < INSTRUCTIONS.index("list_skills()")


def test_nested_unrelated_metadata_has_same_catalog_result(tmp_path):
    root = tmp_path.resolve()
    nested = "[" * 360 + "x" + "]" * 360
    write_manifest(root, "deep", catalog_manifest("deep", "Nested").replace(
        "name: deep", f"name: deep\nextra: {nested}"
    ))

    async def checks(session):
        full = await session.call_tool("list_skills", {})
        compact = await session.call_tool("list_skills", {"compact": True})
        assert not full.isError and not compact.isError
        assert compact.structuredContent == full.structuredContent

    run_client([root], checks)


def test_installed_parent_uses_isolated_server(monkeypatch, tmp_path):
    import skillbridge

    monkeypatch.setattr(skillbridge, "__file__", str(tmp_path / "installed/skillbridge/__init__.py"))
    env = {"PYTHONPATH": "unexpected"}
    assert server_args(env) == ["-I", "-B", "-m", "skillbridge"]
    assert "PYTHONPATH" not in env
