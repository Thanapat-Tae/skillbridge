"""Check an installed SkillBridge over MCP stdio using only synthetic data."""

import argparse
import asyncio
from importlib.metadata import version
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory, TemporaryFile
import tomllib


REPO = Path(__file__).resolve().parents[1]
NAME = "installation-check"
MANIFEST = f"---\nname: {NAME}\ndescription: Synthetic installation test\n---\nTest body.\n"
REFERENCE = "references/example.md"
TOOLS = {"load_skill", "read_reference", "list_skills", "inspect_skill", "search_skills"}


def require(condition):
    if not condition:
        raise ValueError("Unexpected installation check result")


async def exercise(session, tools_expected):
    await session.initialize()
    tools = (await session.list_tools()).tools
    require(len(tools) == len(tools_expected) and {t.name for t in tools} == tools_expected)
    require(all(t.annotations and t.annotations.readOnlyHint is True for t in tools))

    async def call(tool, **args):
        print(f"Checking {tool}...", flush=True)
        result = await session.call_tool(tool, args)
        require(not result.isError)
        return result

    catalog = (await call("list_skills", compact=True)).structuredContent
    require(not catalog["errors"] and [s["name"] for s in catalog["skills"]] == [NAME])
    if "search_skills" in tools_expected:
        found = (await call("search_skills", query=NAME, limit=1)).structuredContent
        require(found["skills"][0]["name"] == NAME and found["needs_fallback"] is False)
    info = (await call("inspect_skill", name=NAME)).structuredContent
    require(info["name"] == NAME and [f["path"] for f in info["files"]] == [REFERENCE])
    loaded = await call("load_skill", name=NAME)
    require(loaded.content[0].text == MANIFEST)
    ref = await call("read_reference", name=NAME, path=REFERENCE)
    require(ref.content[0].text == "Example.\n")
    denied = await session.call_tool("read_reference", {"name": NAME, "path": "../outside.md"})
    require(denied.isError)


async def check(launcher, tools_expected, *, managed=False):
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    command, args = sys.executable, ["-I", "-B", "-m", "skillbridge"]
    if launcher:
        command = str(Path(os.environ["SystemRoot"]) / "System32" / "cmd.exe")
        args = ["/d", "/c", "start-skillbridge.cmd"]
    with TemporaryDirectory(prefix="skillbridge-check-") as temp:
        root = Path(temp).resolve()
        skill = root / NAME
        (skill / "references").mkdir(parents=True)
        (skill / "SKILL.md").write_bytes(MANIFEST.encode())
        (skill / REFERENCE).write_bytes(b"Example.\n")
        (root / "outside.md").write_bytes(b"Outside.\n")
        env = {"SKILLBRIDGE_ROOTS": str(root)}
        if managed:
            env["SKILLBRIDGE_CHECK_PYTHON"] = sys.executable
        server = StdioServerParameters(command=command, args=args, cwd=str(REPO), env=env)
        # A stale launcher can serve an identical tool set from an older
        # installation. Require the managed launcher's selection confirmation.
        with TemporaryFile() if managed else open(os.devnull, "wb") as quiet:
            async with asyncio.timeout(45), stdio_client(server, errlog=quiet) as streams:
                async with ClientSession(*streams) as session:
                    await exercise(session, tools_expected)
            if managed:
                quiet.seek(0)
                require(b"SkillBridge launcher selection verified" in quiet.read(4096).splitlines())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--launcher", action="store_true", help="Test the Windows CMD launcher")
    parser.add_argument("--expected-version", help="Verify a managed installation or rollback")
    options = parser.parse_args()
    try:
        import skillbridge

        with (REPO / "pyproject.toml").open("rb") as config:
            expected = options.expected_version or tomllib.load(config)["project"]["version"]
        require(version("skillbridge") == skillbridge.__version__ == expected)
    except Exception:
        sys.exit("Package or version check failed. Verify the interpreter and checkout.")
    print(f"SkillBridge {expected} - checking local MCP startup...", flush=True)
    try:
        tools_expected = TOOLS - {"search_skills"} if expected == "0.4.0" else TOOLS
        managed = options.launcher and options.expected_version is not None
        asyncio.run(check(options.launcher, tools_expected, managed=managed))
    except Exception:
        sys.exit("Local check failed. See docs/troubleshooting.md and the last step above.")
    print(f"{len(tools_expected)} read-only tools passed. The local check is complete.")


if __name__ == "__main__":
    main()
