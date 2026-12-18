"""Exercise the 1.x compatibility baseline across a real MCP stdio session."""

import json
from pathlib import Path

from test_server import expect_text, run_client


SNAPSHOT = Path(__file__).with_name("contract_v1.json")


def test_v1_advertised_tools(tmp_path):
    expected = json.loads(SNAPSHOT.read_text(encoding="utf-8"))

    async def checks(session):
        listing = await session.list_tools()
        assert listing.nextCursor is None
        assert sorted(t.name for t in listing.tools) == sorted(expected)
        for tool in listing.tools:
            assert tool.annotations.readOnlyHint is True
            actual = {
                "inputSchema": tool.inputSchema,
                "outputSchema": tool.outputSchema,
                "readOnlyHint": tool.annotations.readOnlyHint,
            }
            # Compare JSON, since Python treats True and 1 as equal.
            assert json.dumps(actual, sort_keys=True, indent=2) == json.dumps(
                expected[tool.name], sort_keys=True, indent=2
            ), tool.name

    run_client([tmp_path.resolve()], checks)


async def structured(session, tool, **args):
    result = await session.call_tool(tool, args)
    assert not result.isError, result.content
    assert isinstance(result.structuredContent, dict)
    return result.structuredContent


def test_v1_discovery_to_explicit_read(tmp_path):
    first, second = (tmp_path.resolve() / x for x in ("first", "second"))
    name = "example"
    description = "é" * 79 + "中文"
    manifest = f"---\r\nname: {name}\r\ndescription: {description}\r\n---\r\nBody\r\n"
    folder = first / name
    (folder / "refs").mkdir(parents=True)
    (folder / "SKILL.md").write_bytes(manifest.encode())
    (folder / "refs/guide.txt").write_bytes(b"Private example\r\n")
    (second / name).mkdir(parents=True)
    (second / name / "SKILL.md").write_bytes(b"---\nname: example\ndescription: Shadow\n---\n")

    async def checks(session):
        full = {"skills": [{"name": name, "description": description}], "errors": []}
        preview = {"name": name, "description": "é" * 79 + "…"}
        empty = {"skills": [], "errors": []}
        assert await structured(session, "list_skills") == full
        assert await structured(session, "list_skills", compact=True) == {
            "skills": [preview], "errors": [],
        }
        assert await structured(session, "search_skills", query=" EXAMPLE ", limit=1) == {
            "skills": [preview], "has_more": False, "needs_fallback": False,
            "errors": [], "error_count": 0,
        }
        assert (await structured(session, "inspect_skill", name=name))["invocation"] == "automatic"

        # A new restriction on the winning copy must take effect in this session.
        (folder / "agents").mkdir()
        (folder / "agents/openai.yaml").write_bytes(b"policy:\n  allow_implicit_invocation: false\n")
        assert await structured(session, "list_skills", compact=False, extra=True) == full
        assert await structured(session, "list_skills", compact=True) == empty
        assert await structured(session, "search_skills", query=name) == {
            **empty, "has_more": False, "needs_fallback": True, "error_count": 0,
        }
        inspection = await structured(session, "inspect_skill", name=name)
        assert inspection["invocation"] == "explicit_only"
        assert inspection["truncated"] is False
        assert "refs/guide.txt" in {item["path"] for item in inspection["files"]}
        assert "Private example" not in json.dumps(inspection)
        await expect_text(session, "load_skill", {"name": name, "extra": True}, manifest)
        args = {"name": name, "path": "refs/guide.txt", "extra": True}
        await expect_text(session, "read_reference", args, "Private example\r\n")

        for tool, invalid in (
            ("inspect_skill", {"name": name, "extra": True}),
            ("search_skills", {"query": name, "extra": True}),
            ("load_skill", {"name": "EXAMPLE"}),
            ("read_reference", {"name": name, "path": "../guide.txt"}),
        ):
            assert (await session.call_tool(tool, invalid)).isError, tool

        # Explicit reads must also recheck the winning manifest.
        (folder / "SKILL.md").unlink()
        for tool, request in (("load_skill", {"name": name}), ("read_reference", args)):
            assert (await session.call_tool(tool, request)).isError, tool
        catalog = await structured(session, "list_skills")
        assert catalog["skills"] == []
        assert [error["name"] for error in catalog["errors"]] == [name]

    run_client([first, second], checks)


def test_v1_search_boundaries_and_partial_errors(tmp_path):
    root = tmp_path.resolve()
    for index in range(21):
        name = f"entry-{index:02d}"
        (root / name).mkdir()
        (root / name / "SKILL.md").write_bytes(
            f"---\nname: {name}\ndescription: Watercolor\n---\n".encode()
        )
    for index in range(7):
        (root / f"broken-{index}").mkdir()

    async def checks(session):
        catalog = await structured(session, "list_skills", compact=True)
        assert len(catalog["errors"]) == 7
        for options, count in (({}, 5), ({"limit": 20}, 20)):
            result = await structured(session, "search_skills", query="watercolor", **options)
            assert result["skills"] == catalog["skills"][:count]
            assert result["has_more"] is True
            assert result["needs_fallback"] is True
            assert result["errors"] == catalog["errors"][:5]
            assert result["error_count"] == 7
        miss = await structured(session, "search_skills", query="z" * 512)
        assert miss["skills"] == []
        assert miss["needs_fallback"] is True
        assert miss["has_more"] is False

    run_client([root], checks)
