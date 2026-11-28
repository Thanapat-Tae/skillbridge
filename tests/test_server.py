import asyncio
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
    (outside / "private-skill" / "SKILL.md").write_text("Private fixture", encoding="utf-8")
    (outside / "secret.txt").write_text("Private fixture", encoding="utf-8")
    return first, second, outside


def run_client(roots, checks):
    parameters = StdioServerParameters(
        command=sys.executable,
        args=["-m", "skillbridge"],
        env={
            "SKILLBRIDGE_ROOTS": os.pathsep.join(map(str, roots)),
            "PYTHONPATH": str(Path(__file__).resolve().parents[1] / "src"),
        },
    )

    async def run():
        async with stdio_client(parameters) as streams:
            async with ClientSession(*streams) as session:
                await session.initialize()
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
        assert set(tools) == {"load_skill", "read_reference"}
        for name, required in (("load_skill", ["name"]), ("read_reference", ["name", "path"])):
            assert tools[name].annotations.readOnlyHint is True
            assert tools[name].inputSchema["required"] == required

        await expect_text(session, "load_skill", {"name": "example"},
                          "# Synthetic skill\r\n\r\nKeep this newline.\r\n")
        await expect_text(session, "load_skill", {"name": "second-skill"}, "Second root")
        for path in ["docs/guide.txt", r"docs\guide.txt"]:
            await expect_text(session, "read_reference", {"name": "example", "path": path},
                              "Reference café\n")

    run_client([first, second], checks)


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

    run_client([first], checks)


@pytest.mark.skipif(os.name != "nt", reason="Windows junctions")
def test_windows_junction_escape_is_rejected(library):
    first, _, outside = library
    for link, target in [
        (first / "linked-skill", outside / "private-skill"),
        (first / "example" / "linked-dir", outside),
    ]:
        subprocess.run(["cmd.exe", "/d", "/c", "mklink", "/J", str(link), str(target)],
                       check=True, capture_output=True)

    async def checks(session):
        await expect_error(session, "load_skill", {"name": "linked-skill"}, "Unauthorized path")
        await expect_error(session, "read_reference",
                           {"name": "example", "path": "linked-dir/secret.txt"}, "Unauthorized path")

    run_client([first], checks)


def test_hard_link_escape_is_rejected(library):
    first, _, outside = library
    os.link(outside / "secret.txt", first / "example" / "hard-link.txt")

    async def checks(session):
        await expect_error(session, "read_reference",
                           {"name": "example", "path": "hard-link.txt"}, "Unauthorized path")

    run_client([first], checks)


def test_missing_configuration_fails_on_startup():
    env = os.environ.copy()
    env.pop("SKILLBRIDGE_ROOTS", None)
    env["PYTHONPATH"] = str(Path(__file__).resolve().parents[1] / "src")
    result = subprocess.run([sys.executable, "-m", "skillbridge"], env=env, input="",
                            capture_output=True, text=True, timeout=10)
    assert result.returncode != 0
    assert result.stdout == ""
    assert "Set SKILLBRIDGE_ROOTS" in result.stderr
